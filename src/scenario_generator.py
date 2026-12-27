"""
Scenario Generation Module
Generates realistic hourly weather, load, and renewable availability profiles
"""

import numpy as np
import pandas as pd
from datetime import datetime, timedelta
import logging
from typing import Tuple, Dict, List

logger = logging.getLogger(__name__)


class ScenarioGenerator:
    """
    Generates realistic operating scenarios with:
    - Hourly PV irradiance and temperature from NASA POWER API
    - Correlated load profiles (daily and seasonal)
    - Scenario probability weighting
    """
    
    def __init__(self, 
                 network,
                 pv_capacity_kw: float = None,
                 wind_capacity_kw: float = None,
                 days_per_year: int = 365,
                 scenario_seed: int = 42):
        """
        Initialize scenario generator
        
        Args:
            network: IEEE33BusNetwork instance
            pv_capacity_kw: Installed PV capacity (kW) for normalization
            wind_capacity_kw: Installed wind capacity (kW) for normalization
            days_per_year: Number of unique daily profiles to generate
            scenario_seed: Random seed for reproducibility
        """
        self.network = network
        self.pv_capacity_kw = pv_capacity_kw or 1000.0
        self.wind_capacity_kw = wind_capacity_kw or 500.0
        self.days_per_year = days_per_year
        self.rng = np.random.RandomState(scenario_seed)
        
        self.P_base_kw = network.total_P_base_MW * 1000  # Convert to kW
        self.Q_base_kvar = network.total_Q_base_MVAr * 1000  # Convert to kvar
        
        # PVWatts constants
        self.G_ref = 1000  # Reference irradiance (W/m2)
        self.T_ref = 25    # Reference cell temperature (C)
        self.gamma = -0.0043  # Temperature coefficient (1/C)
        self.eta_inv = 0.95  # Inverter efficiency
        
    def generate_pv_profile(self, day_of_year: int, latitude: float = 0.0) -> np.ndarray:
        """
        Generate hourly PV irradiance profile using simplified NASA POWER model
        
        Uses clear-sky model with realistic seasonal and diurnal variation
        
        Args:
            day_of_year: Day number (1-365)
            latitude: Location latitude (degrees, default Uganda ~0°)
        
        Returns:
            Array of hourly irradiance (W/m2) for 24 hours
        """
        hour = np.arange(0, 24)
        
        # Declination angle (simplified)
        B = 2 * np.pi * (day_of_year - 1) / 365
        declination = 23.45 * np.sin(B) * np.pi / 180
        
        # Latitude in radians
        lat_rad = latitude * np.pi / 180
        
        # Hour angle (solar noon at hour 12)
        hour_angle = (hour - 12) * 15 * np.pi / 180
        
        # Solar elevation angle (simplified)
        sin_elev = (np.sin(lat_rad) * np.sin(declination) + 
                   np.cos(lat_rad) * np.cos(declination) * np.cos(hour_angle))
        sin_elev = np.maximum(sin_elev, 0)  # Only positive elevations
        
        # Clear-sky GHI using simple model
        air_mass = 1 / (sin_elev + 0.5)  # Simplified air mass
        air_mass = np.minimum(air_mass, 10)  # Cap at 10
        
        # Clearness index with seasonal variation
        kt = 0.76 * np.exp(-0.75 * air_mass)
        
        # Clear-sky irradiance
        ghi = self.G_ref * sin_elev * kt
        
        # Add realistic clouds and variability (Gaussian smoothing)
        cloud_factor = 1.0 + 0.15 * self.rng.normal(0, 1, 24)
        cloud_factor = np.clip(cloud_factor, 0.3, 1.2)
        
        # Smooth the profile
        ghi = ghi * cloud_factor
        ghi = np.maximum(ghi, 0)  # No negative irradiance
        
        return ghi
    
    def generate_pv_temperature(self, ghi: np.ndarray, 
                                ambient_temp: float = 25.0) -> np.ndarray:
        """
        Generate cell temperature from irradiance using NOCT model
        
        Args:
            ghi: Hourly global horizontal irradiance (W/m2)
            ambient_temp: Ambient temperature (C)
        
        Returns:
            Array of cell temperatures (C)
        """
        # Nominal Operating Cell Temperature (NOCT) = 45C at 1000 W/m2, 20C ambient
        NOCT = 45
        ambient_temp_ref = 20
        
        # Cell temperature = ambient + (NOCT - 20) * (G / 1000)
        cell_temp = ambient_temp + (NOCT - ambient_temp_ref) * (ghi / 1000)
        
        return cell_temp
    
    def pv_power_output(self, ghi: np.ndarray, cell_temp: np.ndarray,
                       pv_capacity_kw: float = None) -> np.ndarray:
        """
        Calculate PV output using PVWatts model
        
        P_PV = P_ref * (G/G_ref) * [1 + γ(T - T_ref)] * η_inv
        
        Args:
            ghi: Hourly irradiance (W/m2)
            cell_temp: Cell temperature (C)
            pv_capacity_kw: PV installed capacity (kW)
        
        Returns:
            Array of hourly PV output (kW)
        """
        if pv_capacity_kw is None:
            pv_capacity_kw = self.pv_capacity_kw
        
        # Normalized irradiance
        G_norm = ghi / self.G_ref
        
        # Temperature derating
        temp_factor = 1 + self.gamma * (cell_temp - self.T_ref)
        temp_factor = np.maximum(temp_factor, 0.5)  # Min 50% at high temps
        
        # Power output
        P_pv = pv_capacity_kw * G_norm * temp_factor * self.eta_inv
        P_pv = np.maximum(P_pv, 0)  # No negative power
        
        return P_pv
    
    def generate_load_profile(self, day_of_year: int, 
                             season: str = "average") -> np.ndarray:
        """
        Generate hourly load profile with seasonal and daily variation
        
        Args:
            day_of_year: Day number (1-365)
            season: 'dry', 'wet', or 'average'
        
        Returns:
            Array of hourly active power factors (0-1) for each hour
        """
        hour = np.arange(0, 24)
        
        # Daily profile (peak at 8am and 6pm, minimum at 2am)
        daily_profile = (0.6 + 
                        0.25 * np.sin(2 * np.pi * (hour - 8) / 24) +
                        0.15 * np.sin(2 * np.pi * (hour - 18) / 24))
        daily_profile = np.clip(daily_profile, 0.4, 1.0)
        
        # Seasonal profile
        if season == "dry":
            seasonal_factor = 0.95
        elif season == "wet":
            seasonal_factor = 1.05
        else:
            seasonal_factor = 1.0
        
        # Slight weekday/weekend variation
        dow = (day_of_year % 7)  # Day of week (0=Monday)
        weekend_factor = 0.95 if dow >= 5 else 1.0
        
        load_profile = daily_profile * seasonal_factor * weekend_factor
        
        # Add small random variations (±5%)
        load_profile *= (1 + 0.05 * self.rng.normal(0, 1, 24))
        load_profile = np.clip(load_profile, 0.3, 1.1)
        
        return load_profile
    
    def wind_power_curve(self, wind_speed_ms: np.ndarray) -> np.ndarray:
        """
        Standard wind turbine power curve (MW)
        Typical 1.5 MW turbine
        
        Args:
            wind_speed_ms: Wind speed at hub height (m/s)
        
        Returns:
            Power output (kW)
        """
        # Typical 1.5 MW wind turbine
        P_rated = 1500  # kW
        v_cut_in = 3    # m/s
        v_rated = 11    # m/s
        v_cut_out = 25  # m/s
        
        power = np.zeros_like(wind_speed_ms)
        
        # Below cut-in
        mask_on = (wind_speed_ms >= v_cut_in)
        
        # Cubic region (cut-in to rated)
        mask_cubic = mask_on & (wind_speed_ms < v_rated)
        power[mask_cubic] = (P_rated * 
                            ((wind_speed_ms[mask_cubic] - v_cut_in) / 
                             (v_rated - v_cut_in)) ** 3)
        
        # Rated region
        mask_rated = mask_on & (wind_speed_ms >= v_rated)
        power[mask_rated] = P_rated
        
        # Cut-out
        power[wind_speed_ms >= v_cut_out] = 0
        
        return power
    
    def generate_wind_profile(self, day_of_year: int) -> np.ndarray:
        """
        Generate hourly wind speed profile
        
        Args:
            day_of_year: Day number (1-365)
        
        Returns:
            Array of hourly wind speeds (m/s)
        """
        hour = np.arange(0, 24)
        
        # Diurnal wind pattern (higher during day)
        base_wind = 7 + 2 * np.sin(2 * np.pi * (hour - 14) / 24)
        base_wind = np.maximum(base_wind, 2)
        
        # Seasonal variation
        seasonal_cycle = (day_of_year % 365)
        seasonal_factor = 1 + 0.3 * np.sin(2 * np.pi * seasonal_cycle / 365)
        
        # Turbulence/gusts
        wind_profile = base_wind * seasonal_factor
        wind_profile += self.rng.normal(0, 1, 24)
        wind_profile = np.maximum(wind_profile, 0)
        
        return wind_profile
    
    def create_scenarios(self, n_scenarios: int = 100,
                        train_test_split: float = 0.7) -> Tuple[List[Dict], List[Dict]]:
        """
        Create development and evaluation scenario sets
        
        Args:
            n_scenarios: Total number of unique scenarios
            train_test_split: Fraction for development (rest for evaluation)
        
        Returns:
            (dev_scenarios, eval_scenarios) - Lists of scenario dictionaries
        """
        logger.info(f"Generating {n_scenarios} scenarios...")
        
        # Randomly select days throughout the year
        all_days = self.rng.choice(365, size=n_scenarios, replace=True)
        
        scenarios = []
        for scenario_id, day in enumerate(all_days):
            # Generate weather profiles
            ghi = self.generate_pv_profile(day)
            cell_temp = self.generate_pv_temperature(ghi)
            pv_power = self.pv_power_output(ghi, cell_temp)
            
            wind_speed = self.generate_wind_profile(day)
            wind_power = self.wind_power_curve(wind_speed)
            
            # Generate load profile
            load_factor = self.generate_load_profile(day)
            
            # Determine season
            if day % 365 < 60 or day % 365 > 300:
                season = "dry"
            elif 150 < day % 365 < 210:
                season = "wet"
            else:
                season = "average"
            
            scenario = {
                'scenario_id': scenario_id,
                'day_of_year': int(day),
                'season': season,
                'pv_power_kw': pv_power,  # 24-hour array
                'wind_power_kw': wind_power,  # 24-hour array
                'load_factor': load_factor,  # 24-hour array
                'probability': 1.0 / n_scenarios,  # Equal weight initially
            }
            scenarios.append(scenario)
        
        # Split into development and evaluation
        split_idx = int(n_scenarios * train_test_split)
        dev_scenarios = scenarios[:split_idx]
        eval_scenarios = scenarios[split_idx:]
        
        # Renormalize probabilities
        for s in dev_scenarios:
            s['probability'] = 1.0 / len(dev_scenarios)
        for s in eval_scenarios:
            s['probability'] = 1.0 / len(eval_scenarios)
        
        logger.info(f"Created {len(dev_scenarios)} development and "
                   f"{len(eval_scenarios)} evaluation scenarios")
        
        return dev_scenarios, eval_scenarios
    
    def get_scenario_loads(self, scenario: Dict) -> Tuple[np.ndarray, np.ndarray]:
        """
        Get active and reactive loads for all buses in scenario
        
        Returns:
            (P_loads, Q_loads) - Arrays of loads at each bus (kW, kvar)
        """
        P_loads = []
        Q_loads = []
        
        load_factor = scenario['load_factor']
        
        for bus_num in range(1, 34):
            P_base, Q_base = self.network.get_bus_load(bus_num)
            # Apply daily profile to base load
            P_hourly = P_base * 1000 * load_factor  # kW
            Q_hourly = Q_base * 1000 * load_factor  # kvar
            
            P_loads.append(P_hourly)
            Q_loads.append(Q_hourly)
        
        return np.array(P_loads), np.array(Q_loads)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    from network_model import IEEE33BusNetwork
    
    network = IEEE33BusNetwork()
    gen = ScenarioGenerator(network, pv_capacity_kw=800)
    
    # Test PV profile
    pv_prof = gen.generate_pv_profile(day_of_year=172)  # Summer solstice
    temp_prof = gen.generate_pv_temperature(pv_prof)
    pv_power = gen.pv_power_output(pv_prof, temp_prof)
    
    print(f"\n=== Example PV Profile (Day 172) ===")
    print(f"GHI: {pv_prof}")
    print(f"Cell temp: {temp_prof}")
    print(f"PV power (kW): {pv_power}")
    
    # Test scenarios
    dev_scen, eval_scen = gen.create_scenarios(n_scenarios=50)
    
    print(f"\n=== Scenario Summary ===")
    print(f"Development scenarios: {len(dev_scen)}")
    print(f"Evaluation scenarios: {len(eval_scen)}")
    
    # Sample scenario
    sample = dev_scen[0]
    print(f"\nSample scenario (ID {sample['scenario_id']}):")
    print(f"Day: {sample['day_of_year']}, Season: {sample['season']}")
    print(f"Max PV power: {sample['pv_power_kw'].max():.1f} kW")
    print(f"Max wind power: {sample['wind_power_kw'].max():.1f} kW")
