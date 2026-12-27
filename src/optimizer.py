"""
Particle Swarm Optimization for DG and SCB Allocation
"""

import numpy as np
import logging
from typing import Tuple, Dict, List, Callable
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class OptimizationVariables:
    """Encapsulates the fixed allocation plan"""
    # DG placement and sizing
    dg_buses: List[int]           # Bus indices for DG (0-based)
    dg_types: List[str]            # 'PV' or 'Wind'
    dg_power_kw: List[float]        # Active power rating (kW)
    dg_apparent_power_kva: List[float]  # Apparent power rating (kVA)
    
    # SCB placement and sizing
    scb_buses: List[int]           # Bus indices for SCB (0-based)
    scb_steps: List[int]           # Number of discrete capacitor steps
    
    @staticmethod
    def from_vector(x: np.ndarray, n_buses: int = 33) -> 'OptimizationVariables':
        """Decode optimization vector to variables"""
        # This will be implemented with specific encoding scheme
        raise NotImplementedError("Use specific encoding in optimizer")
    
    def to_vector(self) -> np.ndarray:
        """Encode variables to optimization vector"""
        raise NotImplementedError("Use specific encoding in optimizer")


class DGSCBOptimizer:
    """
    Particle Swarm Optimization for joint DG and SCB allocation
    
    Implements the fixed-plan multi-scenario optimization from the research proposal
    """
    
    def __init__(self,
                 network,
                 pf_solver,
                 scenario_gen,
                 dev_scenarios: List[Dict],
                 max_dg_units: int = 5,
                 max_scb_units: int = 5,
                 max_iterations: int = 100,
                 swarm_size: int = 50,
                 w: float = 0.7,         # Inertia weight
                 c1: float = 1.5,        # Cognitive coefficient
                 c2: float = 1.5,        # Social coefficient
                 weights: Tuple[float, float, float] = None):
        """
        Initialize optimizer
        
        Args:
            network: IEEE33BusNetwork instance
            pf_solver: ACPowerFlow instance
            scenario_gen: ScenarioGenerator instance
            dev_scenarios: List of development scenarios
            max_dg_units: Maximum number of DG units to place
            max_scb_units: Maximum number of SCB units to place
            max_iterations: PSO iterations
            swarm_size: Number of particles
            w, c1, c2: PSO parameters
            weights: (w_loss, w_voltage, w_cost) for objective normalization
        """
        self.network = network
        self.pf_solver = pf_solver
        self.scenario_gen = scenario_gen
        self.dev_scenarios = dev_scenarios
        
        self.n_buses = 33
        self.max_dg_units = max_dg_units
        self.max_scb_units = max_scb_units
        self.max_iterations = max_iterations
        self.swarm_size = swarm_size
        self.w = w
        self.c1 = c1
        self.c2 = c2
        
        # Objective weights (normalized)
        if weights is None:
            weights = (1/3, 1/3, 1/3)
        self.w_loss, self.w_voltage, self.w_cost = weights
        
        # DG constraints
        self.dg_min_capacity_kw = 50
        self.dg_max_capacity_kw = 1000
        self.dg_min_power_factor = 0.95
        
        # SCB constraints
        self.scb_step_size_kvar = 50
        self.scb_max_steps = 10
        self.scb_max_capacity_kvar = 500
        
        # Economic parameters (Uganda Shillings)
        self.pv_capex_ugx_per_kw = 3_500_000  # ~$1000/kW at ~3500 UGX/$
        self.wind_capex_ugx_per_kw = 5_000_000
        self.scb_capex_ugx_per_kvar = 50_000
        self.discount_rate = 0.10  # 10% per year
        self.planning_horizon_years = 20
        
        # Reference values for normalization
        self.E_loss_ref_kwh = 100000  # Reference annual loss
        self.V_dev_ref_pu = 0.1       # Reference voltage deviation
        self.cost_ref_ugx = 500_000_000  # Reference cost
        
        # Tracking
        self.iteration_count = 0
        self.best_fitness_history = []
    
    def encode_plan(self, dg_buses: List[int], dg_types: List[str],
                   dg_power_kw: List[float], scb_buses: List[int],
                   scb_steps: List[int]) -> np.ndarray:
        """
        Encode allocation plan to optimization vector
        
        Vector structure:
        [dg_bus_1, dg_type_1, dg_power_1, dg_pf_1, ... scb_bus_1, scb_steps_1, ...]
        """
        x = []
        
        # DG encoding: (bus, type_flag, power_kw, pf)
        for i in range(self.max_dg_units):
            if i < len(dg_buses):
                x.append(dg_buses[i] / self.n_buses)  # Normalized bus
                x.append(1.0 if dg_types[i] == 'Wind' else 0.0)  # Type flag
                x.append(dg_power_kw[i] / self.dg_max_capacity_kw)  # Normalized power
                x.append((self.dg_min_power_factor + 0.05) / 1.0)  # PF (fixed near 1.0)
            else:
                x.extend([0.0, 0.0, 0.0, 0.0])  # Empty slot
        
        # SCB encoding: (bus, steps)
        for i in range(self.max_scb_units):
            if i < len(scb_buses):
                x.append(scb_buses[i] / self.n_buses)  # Normalized bus
                x.append(scb_steps[i] / self.scb_max_steps)  # Normalized steps
            else:
                x.extend([0.0, 0.0])  # Empty slot
        
        return np.array(x, dtype=float)
    
    def decode_plan(self, x: np.ndarray) -> Tuple[List[int], List[str], List[float],
                                                   List[int], List[int]]:
        """Decode optimization vector back to allocation plan"""
        x_idx = 0
        
        # Decode DG
        dg_buses = []
        dg_types = []
        dg_power_kw = []
        
        for i in range(self.max_dg_units):
            bus = int(x[x_idx] * self.n_buses)
            dg_type = 'Wind' if x[x_idx+1] > 0.5 else 'PV'
            power = x[x_idx+2] * self.dg_max_capacity_kw
            x_idx += 4
            
            # Only include if power > min capacity
            if power >= self.dg_min_capacity_kw:
                dg_buses.append(np.clip(bus, 1, 33) - 1)  # 0-based indexing
                dg_types.append(dg_type)
                dg_power_kw.append(power)
        
        # Decode SCB
        scb_buses = []
        scb_steps = []
        
        for i in range(self.max_scb_units):
            bus = int(x[x_idx] * self.n_buses)
            steps = max(0, int(np.round(x[x_idx+1] * self.scb_max_steps)))
            x_idx += 2
            
            # Only include if steps > 0
            if steps > 0:
                scb_buses.append(np.clip(bus, 1, 33) - 1)
                scb_steps.append(steps)
        
        return dg_buses, dg_types, dg_power_kw, scb_buses, scb_steps
    
    def evaluate_plan(self, dg_buses: List[int], dg_types: List[str],
                     dg_power_kw: List[float], scb_buses: List[int],
                     scb_steps: List[int]) -> Tuple[float, float, float, bool]:
        """
        Evaluate an allocation plan across all development scenarios
        
        Returns:
            (normalized_fitness, annual_loss_kwh, voltage_deviation_pu, feasible)
        """
        total_loss_kwh = 0
        total_volt_dev = 0
        feasible = True
        n_hours = 0
        
        # Evaluate across all scenarios
        for scenario in self.dev_scenarios:
            prob = scenario['probability']
            
            # Get loads
            P_loads, Q_loads = self.scenario_gen.get_scenario_loads(scenario)
            
            # Add generation (assume distributed across hours)
            P_gen = np.zeros(33)
            Q_gen = np.zeros(33)
            
            for dg_idx, bus_idx in enumerate(dg_buses):
                if dg_types[dg_idx] == 'PV':
                    pv_avg = scenario['pv_power_kw'].mean()
                    P_gen[bus_idx] += pv_avg
                else:
                    wind_avg = scenario['wind_power_kw'].mean()
                    P_gen[bus_idx] += wind_avg
            
            # Add reactive generation (assume PF = 0.95)
            for bus_idx in range(33):
                if P_gen[bus_idx] > 0:
                    Q_gen[bus_idx] = P_gen[bus_idx] * np.tan(np.arccos(self.dg_min_power_factor))
            
            # Add SCB reactive power
            Q_scb = np.zeros(33)
            for scb_idx, bus_idx in enumerate(scb_buses):
                Q_cap_kvar = scb_steps[scb_idx] * self.scb_step_size_kvar
                Q_scb[bus_idx] = Q_cap_kvar
            
            # Solve power flow
            try:
                result = self.pf_solver.solve(P_loads, Q_loads, P_gen, Q_gen)
            except Exception as e:
                logger.warning(f"Power flow failed: {e}")
                feasible = False
                return 1e6, 1e6, 1e6, False
            
            if not result.success:
                feasible = False
            
            # Check constraints
            if np.any(result.bus_voltage < 0.95) or np.any(result.bus_voltage > 1.05):
                feasible = False
            
            # Accumulate metrics
            total_loss_kwh += result.P_loss * prob * 24  # 24 hours per scenario
            total_volt_dev += (np.sum(np.abs(result.bus_voltage - 1.0)) / 33 * 
                              prob * 24)
            n_hours += 24
        
        # Calculate lifecycle cost
        capex = 0
        for dg_idx in range(len(dg_buses)):
            if dg_types[dg_idx] == 'PV':
                capex += dg_power_kw[dg_idx] * self.pv_capex_ugx_per_kw
            else:
                capex += dg_power_kw[dg_idx] * self.wind_capex_ugx_per_kw
        
        for scb_idx in range(len(scb_buses)):
            Q_cap_kvar = scb_steps[scb_idx] * self.scb_step_size_kvar
            capex += Q_cap_kvar * self.scb_capex_ugx_per_kvar
        
        # Simplified LCC (capex + annual O&M + replacement, discounted)
        oam_annual = capex * 0.03  # 3% per year
        lcc = capex
        for year in range(1, self.planning_horizon_years + 1):
            lcc += oam_annual / (1 + self.discount_rate) ** year
        
        # Normalize objectives
        f_loss = total_loss_kwh / self.E_loss_ref_kwh
        f_voltage = total_volt_dev / self.V_dev_ref_pu
        f_cost = lcc / self.cost_ref_ugx
        
        # Combined normalized fitness
        fitness = (self.w_loss * f_loss + 
                  self.w_voltage * f_voltage + 
                  self.w_cost * f_cost)
        
        # Penalty for infeasibility
        if not feasible:
            fitness *= 10.0
        
        return fitness, total_loss_kwh, total_volt_dev, feasible
    
    def optimize(self) -> Tuple[np.ndarray, List[Dict]]:
        """
        Run PSO optimization
        
        Returns:
            (best_plan_vector, iteration_history)
        """
        logger.info(f"Starting PSO with {self.swarm_size} particles, "
                   f"{self.max_iterations} iterations")
        
        # Initialize particles
        dim = self.max_dg_units * 4 + self.max_scb_units * 2
        X = self.rng.uniform(0, 1, (self.swarm_size, dim))
        V = self.rng.uniform(-0.1, 0.1, (self.swarm_size, dim))
        
        # Initialize best positions
        pbest = X.copy()
        pbest_fitness = np.full(self.swarm_size, np.inf)
        gbest = X[0].copy()
        gbest_fitness = np.inf
        
        iteration_history = []
        
        for iteration in range(self.max_iterations):
            # Evaluate all particles
            for i in range(self.swarm_size):
                dg_buses, dg_types, dg_power, scb_buses, scb_steps = self.decode_plan(X[i])
                
                fitness, loss, volt_dev, feas = self.evaluate_plan(
                    dg_buses, dg_types, dg_power, scb_buses, scb_steps)
                
                # Update personal best
                if fitness < pbest_fitness[i]:
                    pbest[i] = X[i].copy()
                    pbest_fitness[i] = fitness
                
                # Update global best
                if fitness < gbest_fitness:
                    gbest = X[i].copy()
                    gbest_fitness = fitness
            
            # Update velocities and positions
            r1 = self.rng.uniform(0, 1, (self.swarm_size, dim))
            r2 = self.rng.uniform(0, 1, (self.swarm_size, dim))
            
            V = (self.w * V +
                 self.c1 * r1 * (pbest - X) +
                 self.c2 * r2 * (gbest[np.newaxis, :] - X))
            
            X = X + V
            X = np.clip(X, 0, 1)  # Keep in [0,1]
            
            # Logging
            self.best_fitness_history.append(gbest_fitness)
            
            if (iteration + 1) % 10 == 0:
                logger.info(f"Iteration {iteration+1}: Best fitness = {gbest_fitness:.4f}")
                
                dg_buses, dg_types, dg_power, scb_buses, scb_steps = self.decode_plan(gbest)
                _, loss, volt_dev, feas = self.evaluate_plan(
                    dg_buses, dg_types, dg_power, scb_buses, scb_steps)
                
                iteration_history.append({
                    'iteration': iteration + 1,
                    'fitness': gbest_fitness,
                    'loss_kwh': loss,
                    'voltage_dev_pu': volt_dev,
                    'feasible': feas,
                    'n_dg': len(dg_buses),
                    'n_scb': len(scb_buses),
                })
        
        logger.info(f"PSO completed. Best fitness: {gbest_fitness:.4f}")
        
        return gbest, iteration_history
    
    def set_random_seed(self, seed: int):
        """Set random seed for reproducibility"""
        self.rng = np.random.RandomState(seed)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("PSO optimizer module loaded successfully")
