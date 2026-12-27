"""
Lifecycle Cost Analysis and Economic Evaluation
"""

import numpy as np
import pandas as pd
import logging
from dataclasses import dataclass
from typing import Dict, Tuple

logger = logging.getLogger(__name__)


@dataclass
class EconomicParameters:
    """Economic and technical parameters for LCC"""
    # Costs in Uganda Shillings (UGX)
    pv_capex_ugx_per_kw: float = 3_500_000  # ~$1000/kW at 3500 UGX/$
    wind_capex_ugx_per_kw: float = 5_000_000
    scb_capex_ugx_per_kvar: float = 50_000
    
    # Operations & Maintenance (% of capex per year)
    pv_oam_rate: float = 0.015  # 1.5%
    wind_oam_rate: float = 0.025  # 2.5%
    scb_oam_rate: float = 0.01  # 1%
    
    # Replacement (% of capex, occurring in year N)
    pv_replacement_year: int = 25  # Assume 25-year lifespan
    wind_replacement_year: int = 20
    scb_replacement_year: int = 30
    
    # Energy price
    energy_tariff_ugx_per_kwh: float = 500  # Average Uganda tariff (~$0.14)
    
    # Economic horizon
    planning_horizon_years: int = 20
    discount_rate: float = 0.10  # 10% per year
    
    # Inflation (simplification: assume constant in real terms)
    inflation_rate: float = 0.0  # 0 = inflation-adjusted to base year


class LifecycleCostAnalysis:
    """
    Performs 20-year lifecycle cost analysis for DG and SCB investments
    Following NIST Handbook 135 methodology
    """
    
    def __init__(self, economic_params: EconomicParameters = None):
        """Initialize with economic parameters"""
        self.params = economic_params or EconomicParameters()
        
    def calculate_lcc(self,
                     dg_capacity_by_type: Dict[str, float],  # kW
                     scb_capacity_kvar: float,  # kvar
                     annual_avoided_loss_kwh: float,  # kWh/year
                     ) -> Tuple[Dict, float, float]:
        """
        Calculate 20-year lifecycle cost (LCC) and net present value
        
        Args:
            dg_capacity_by_type: {'PV': kW, 'Wind': kW}
            scb_capacity_kvar: Total reactive power (kvar)
            annual_avoided_loss_kwh: Energy losses avoided annually (kWh)
        
        Returns:
            (cost_breakdown_dict, total_lcc_ugx, net_present_benefit_ugx)
        """
        
        # Capital Expenditure
        capex_dg_pv = dg_capacity_by_type.get('PV', 0) * self.params.pv_capex_ugx_per_kw
        capex_dg_wind = dg_capacity_by_type.get('Wind', 0) * self.params.wind_capex_ugx_per_kw
        capex_dg_total = capex_dg_pv + capex_dg_wind
        
        capex_scb = scb_capacity_kvar * self.params.scb_capex_ugx_per_kvar
        
        capex_total = capex_dg_total + capex_scb
        
        # Initialize cost tracking
        costs = {
            'capex': capex_total,
            'oam_total': 0,
            'replacement_total': 0,
            'discounted_total': capex_total,  # Initial capex (year 0)
        }
        
        # Annual O&M costs
        oam_pv_annual = capex_dg_pv * self.params.pv_oam_rate
        oam_wind_annual = capex_dg_wind * self.params.wind_oam_rate
        oam_scb_annual = capex_scb * self.params.scb_oam_rate
        oam_annual_total = oam_pv_annual + oam_wind_annual + oam_scb_annual
        
        # Calculate discounted O&M and replacements
        for year in range(1, self.params.planning_horizon_years + 1):
            # O&M costs
            discount_factor = 1 / (1 + self.params.discount_rate) ** year
            discounted_oam = oam_annual_total * discount_factor
            costs['oam_total'] += discounted_oam
            costs['discounted_total'] += discounted_oam
            
            # Replacement costs (if applicable)
            if year == self.params.pv_replacement_year and capex_dg_pv > 0:
                replacement_pv = capex_dg_pv * 0.8  # 80% of original cost
                costs['replacement_total'] += replacement_pv * discount_factor
                costs['discounted_total'] += replacement_pv * discount_factor
            
            if year == self.params.wind_replacement_year and capex_dg_wind > 0:
                replacement_wind = capex_dg_wind * 0.8
                costs['replacement_total'] += replacement_wind * discount_factor
                costs['discounted_total'] += replacement_wind * discount_factor
        
        # Energy benefits (avoided loss cost)
        avoided_loss_value_annual = annual_avoided_loss_kwh * self.params.energy_tariff_ugx_per_kwh
        
        pv_benefit_total = 0
        for year in range(1, self.params.planning_horizon_years + 1):
            discount_factor = 1 / (1 + self.params.discount_rate) ** year
            # PV generation benefit (assumed 20% annual degradation, 5% per year for wind)
            pv_capacity_remaining = dg_capacity_by_type.get('PV', 0) * (1 - 0.005) ** year
            if pv_capacity_remaining > 0:
                pv_generation_annual = pv_capacity_remaining * 1500  # ~1500 kWh/kWp/year
                pv_benefit_total += pv_generation_annual * self.params.energy_tariff_ugx_per_kwh * discount_factor
        
        # Net Present Benefit = PV of avoided losses - PV of incremental costs
        npb = avoided_loss_value_annual * self.params.planning_horizon_years - costs['discounted_total']
        
        # Create cost breakdown
        cost_breakdown = {
            'initial_capex_ugx': int(capex_total),
            'capex_pv_ugx': int(capex_dg_pv),
            'capex_wind_ugx': int(capex_dg_wind),
            'capex_scb_ugx': int(capex_scb),
            'discounted_oam_ugx': int(costs['oam_total']),
            'discounted_replacement_ugx': int(costs['replacement_total']),
            'total_lcc_ugx': int(costs['discounted_total']),
            'annual_avoided_loss_kwh': float(annual_avoided_loss_kwh),
            'annual_avoided_loss_cost_ugx': int(avoided_loss_value_annual),
            'pv_generation_benefit_ugx': int(pv_benefit_total),
            'net_present_benefit_ugx': int(npb),
            'payback_period_years': (capex_total / avoided_loss_value_annual) if avoided_loss_value_annual > 0 else np.inf,
        }
        
        return cost_breakdown, costs['discounted_total'], npb
    
    def sensitivity_analysis(self,
                            dg_capacity_by_type: Dict[str, float],
                            scb_capacity_kvar: float,
                            annual_avoided_loss_kwh: float,
                            parameter: str = 'discount_rate',
                            range_pct: Tuple[float, float] = (-20, 20)) -> pd.DataFrame:
        """
        Perform sensitivity analysis on LCC
        
        Args:
            dg_capacity_by_type: Capacity by type
            scb_capacity_kvar: SCB capacity
            annual_avoided_loss_kwh: Annual avoided losses
            parameter: Parameter to vary ('discount_rate', 'tariff', 'capex')
            range_pct: Percentage range to test (min, max)
        
        Returns:
            DataFrame with sensitivity results
        """
        results = []
        
        # Create parameter range
        base_value = getattr(self.params, f"{parameter}_ugx_per_kwh" if parameter == 'tariff' else parameter)
        values = np.linspace(base_value * (1 + range_pct[0]/100),
                            base_value * (1 + range_pct[1]/100),
                            9)
        
        for value in values:
            # Temporarily modify parameter
            old_value = getattr(self.params, parameter)
            setattr(self.params, parameter, value)
            
            # Recalculate LCC
            cost_breakdown, lcc, npb = self.calculate_lcc(
                dg_capacity_by_type, scb_capacity_kvar, annual_avoided_loss_kwh)
            
            results.append({
                'parameter': parameter,
                'value': value,
                'lcc_ugx': cost_breakdown['total_lcc_ugx'],
                'npb_ugx': cost_breakdown['net_present_benefit_ugx'],
                'payback_years': cost_breakdown['payback_period_years'],
            })
            
            # Restore parameter
            setattr(self.params, parameter, old_value)
        
        return pd.DataFrame(results)


class PerformanceEvaluator:
    """
    Evaluates technical and economic performance of a fixed allocation plan
    """
    
    def __init__(self, 
                 network,
                 pf_solver,
                 scenario_gen,
                 economic_params: EconomicParameters = None):
        """Initialize evaluator"""
        self.network = network
        self.pf_solver = pf_solver
        self.scenario_gen = scenario_gen
        self.lcc = LifecycleCostAnalysis(economic_params)
    
    def evaluate_case(self,
                     dg_buses: list,
                     dg_types: list,
                     dg_power_kw: list,
                     scb_buses: list,
                     scb_steps: list,
                     scenarios: list,
                     case_name: str = "C0") -> Dict:
        """
        Evaluate technical and economic performance across scenarios
        
        Returns:
            Dictionary with performance metrics
        """
        
        total_loss_kwh = 0
        total_volt_dev = 0
        feasible_count = 0
        
        # Evaluate each scenario
        for scenario in scenarios:
            prob = scenario['probability']
            
            # Get loads
            P_loads, Q_loads = self.scenario_gen.get_scenario_loads(scenario)
            
            # Setup generation
            P_gen = np.zeros(33)
            Q_gen = np.zeros(33)
            
            if case_name != "C0":  # Skip generation for base case
                for dg_idx, bus_idx in enumerate(dg_buses):
                    if dg_types[dg_idx] == 'PV':
                        pv_avg = scenario['pv_power_kw'].mean()
                        P_gen[bus_idx] = pv_avg
                    else:
                        wind_avg = scenario['wind_power_kw'].mean()
                        P_gen[bus_idx] = wind_avg
                
                # Reactive power
                for bus_idx in range(33):
                    if P_gen[bus_idx] > 0:
                        Q_gen[bus_idx] = P_gen[bus_idx] * np.tan(np.arccos(0.95))
                
                # SCB reactive power
                for scb_idx, bus_idx in enumerate(scb_buses):
                    Q_cap_kvar = scb_steps[scb_idx] * 50
                    Q_gen[bus_idx] += Q_cap_kvar
            
            # Power flow
            try:
                result = self.pf_solver.solve(P_loads, Q_loads, P_gen, Q_gen)
                if result.success:
                    total_loss_kwh += result.P_loss * prob * 24
                    total_volt_dev += (np.sum(np.abs(result.bus_voltage - 1.0)) / 33 * prob * 24)
                    feasible_count += 1
            except Exception as e:
                logger.warning(f"Evaluation failed: {e}")
        
        # Economic calculation
        dg_capacity_by_type = {}
        if dg_power_kw:
            for dg_idx, power_kw in enumerate(dg_power_kw):
                dg_type = dg_types[dg_idx]
                dg_capacity_by_type[dg_type] = dg_capacity_by_type.get(dg_type, 0) + power_kw
        
        scb_capacity_kvar = sum(scb_steps) * 50 if scb_steps else 0
        
        cost_breakdown, lcc, npb = self.lcc.calculate_lcc(
            dg_capacity_by_type, scb_capacity_kvar, total_loss_kwh / 365)  # Annual avg
        
        return {
            'case_name': case_name,
            'annual_loss_kwh': total_loss_kwh,
            'avg_voltage_dev_pu': total_volt_dev / len(scenarios),
            'feasibility_rate': feasible_count / len(scenarios),
            'dg_capacity_kw': sum(dg_power_kw) if dg_power_kw else 0,
            'scb_capacity_kvar': scb_capacity_kvar,
            'economics': cost_breakdown,
        }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # Test LCC calculation
    params = EconomicParameters()
    lcc_calc = LifecycleCostAnalysis(params)
    
    dg_cap = {'PV': 500, 'Wind': 0}
    scb_cap = 200
    avoided_loss = 50000
    
    breakdown, lcc_total, npb = lcc_calc.calculate_lcc(dg_cap, scb_cap, avoided_loss)
    
    print(f"\n=== LCC Calculation Example ===")
    print(f"DG Capacity: {dg_cap}")
    print(f"SCB Capacity: {scb_cap} kvar")
    print(f"Annual Avoided Loss: {avoided_loss} kWh")
    print(f"\nTotal LCC: {breakdown['total_lcc_ugx']:,.0f} UGX")
    print(f"Net Present Benefit: {breakdown['net_present_benefit_ugx']:,.0f} UGX")
    print(f"Payback Period: {breakdown['payback_period_years']:.1f} years")
