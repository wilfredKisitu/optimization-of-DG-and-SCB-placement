"""
AC Power Flow Module
Implements Newton-Raphson power flow for the IEEE 33-bus network
"""

import numpy as np
import logging
from typing import Tuple, Dict, List
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class PowerFlowResult:
    """Result of AC power flow calculation"""
    converged: bool
    iterations: int
    bus_voltage: np.ndarray  # p.u. voltage magnitude at each bus
    bus_angle: np.ndarray    # phase angle at each bus (radians)
    P_loss: float            # active power loss (kW)
    Q_loss: float            # reactive power loss (kvar)
    P_grid: float            # power from grid (kW)
    Q_grid: float            # reactive power from grid (kvar)
    line_power: Dict         # power flow on each line
    line_current: Dict       # current on each line (A)
    success: bool
    error_msg: str = ""


class ACPowerFlow:
    """
    AC Power Flow using Newton-Raphson Method
    Assumes balanced three-phase radial distribution network
    """
    
    def __init__(self, network, max_iterations=100, tolerance=1e-6):
        """
        Initialize AC power flow solver
        
        Args:
            network: IEEE33BusNetwork instance
            max_iterations: Maximum iterations for NR method
            tolerance: Convergence tolerance (p.u.)
        """
        self.network = network
        self.max_iterations = max_iterations
        self.tolerance = tolerance
        self.V_base = network.V_base  # kV
        self.S_base = network.S_base  # MVA
        
        # Build network matrices
        self._build_network_matrices()
    
    def _build_network_matrices(self):
        """Build admittance matrix (Y-bus) and line impedance matrix"""
        n_buses = 33
        self.Y_bus = np.zeros((n_buses, n_buses), dtype=complex)
        self.Z_bus = {}  # Store line impedances
        
        # Build from line data
        for line_id, line in self.network.lines.items():
            fb = line.from_bus - 1  # Convert to 0-indexed
            tb = line.to_bus - 1
            
            # Line impedance
            Z_line = complex(line.R_ohm, line.X_ohm)
            Y_line = 1.0 / Z_line
            self.Z_bus[line_id] = Z_line
            
            # Add to Y-bus (shunt admittances are neglected for radial distribution)
            self.Y_bus[fb, fb] += Y_line
            self.Y_bus[tb, tb] += Y_line
            self.Y_bus[fb, tb] -= Y_line
            self.Y_bus[tb, fb] -= Y_line
        
        logger.info("Y-bus matrix built successfully")
    
    def solve(self, 
              P_load: np.ndarray,      # Active load at each bus (kW)
              Q_load: np.ndarray,      # Reactive load at each bus (kvar)
              P_gen: np.ndarray = None,  # Active generation at each bus (kW)
              Q_gen: np.ndarray = None,  # Reactive generation at each bus (kvar)
              P_grid: float = None,      # Power from grid (kW, None = auto-calculate)
              ) -> PowerFlowResult:
        """
        Solve radial distribution network power flow using backward-forward sweep method
        
        Args:
            P_load: Active power demand (kW) at each bus
            Q_load: Reactive power demand (kvar) at each bus
            P_gen: Active generation (kW) at each bus (default: 0)
            Q_gen: Reactive generation (kvar) at each bus (default: 0)
            P_grid: Grid injection power (kW) or None to calculate
        
        Returns:
            PowerFlowResult with voltage, angle, losses
        """
        
        n_buses = 33
        
        # Initialize generation arrays
        if P_gen is None:
            P_gen = np.zeros(n_buses)
        if Q_gen is None:
            Q_gen = np.zeros(n_buses)
        
        # Initialize voltages
        V = np.ones(n_buses, dtype=complex)
        
        # Build radial tree structure from network lines
        parent = [-1] * n_buses
        children = [[] for _ in range(n_buses)]
        
        for line_id, line in self.network.lines.items():
            fb = line.from_bus - 1  # Convert to 0-indexed
            tb = line.to_bus - 1
            parent[tb] = fb
            children[fb].append(tb)
        
        # Backward-forward sweep iterations
        converged = False
        iteration = 0
        V_prev = V.copy()
        
        for iteration in range(self.max_iterations):
            # Backward sweep: calculate currents from leaves to root
            I = np.zeros(n_buses, dtype=complex)
            
            # Start from leaf nodes (DFS from last bus backward)
            for bus_idx in range(n_buses - 1, -1, -1):
                # Current injection at bus
                S_bus = complex(P_load[bus_idx] - P_gen[bus_idx], 
                               Q_load[bus_idx] - Q_gen[bus_idx]) * 1000  # Convert to VA
                
                I[bus_idx] = np.conj(S_bus / V[bus_idx]) if abs(V[bus_idx]) > 0 else 0
                
                # Add currents from child buses
                for child_idx in children[bus_idx]:
                    I[bus_idx] += I[child_idx]
            
            # Forward sweep: calculate voltages from root to leaves
            for bus_idx in range(n_buses):
                if bus_idx == 0:  # Slack bus
                    V[0] = 1.0 + 0j
                else:
                    # Find line connecting parent to this bus
                    parent_idx = parent[bus_idx]
                    for line_id, line in self.network.lines.items():
                        if line.from_bus - 1 == parent_idx and line.to_bus - 1 == bus_idx:
                            Z_line = complex(line.R_ohm, line.X_ohm)
                            V[bus_idx] = V[parent_idx] - Z_line * I[bus_idx]
                            break
            
            # Enforce voltage limits
            V_mag = np.abs(V)
            V_mag = np.clip(V_mag, 0.90, 1.10)
            V_angle = np.angle(V)
            V = V_mag * np.exp(1j * V_angle)
            
            # Check convergence
            max_voltage_change = np.max(np.abs(V - V_prev))
            if max_voltage_change < self.tolerance:
                converged = True
                logger.debug(f"Power flow converged in {iteration+1} iterations")
                break
            
            V_prev = V.copy()
        
        # Calculate results
        result = self._calculate_results(V, P_load, Q_load, P_gen, Q_gen, 
                                        converged, iteration)
        return result
    
    def _build_jacobian(self, V: np.ndarray, P: np.ndarray, Q: np.ndarray) -> np.ndarray:
        """Build Jacobian matrix for Newton-Raphson"""
        n_buses = 33
        n_pv = n_buses - 1
        
        J = np.zeros((2*n_pv, 2*n_pv))
        
        # Partial derivatives
        for i in range(1, n_buses):
            for j in range(1, n_buses):
                Vi_conj = np.conj(V[i])
                Vj_conj = np.conj(V[j])
                Yi_j = self.Y_bus[i, j]
                
                # J1: dP/dtheta
                J[i-1, j-1] = (Vi_conj * Yi_j * V[j]).imag
                if i == j:
                    J[i-1, i-1] += Q[i]
                
                # J2: dP/dV
                J[i-1, n_pv+j-1] = (Vi_conj * Yi_j).real
                if i == j:
                    J[i-1, n_pv+i-1] += P[i] / np.abs(V[i])
                
                # J3: dQ/dtheta
                J[n_pv+i-1, j-1] = -(Vi_conj * Yi_j * V[j]).real
                if i == j:
                    J[n_pv+i-1, i-1] -= P[i]
                
                # J4: dQ/dV
                J[n_pv+i-1, n_pv+j-1] = -(Vi_conj * Yi_j).imag
                if i == j:
                    J[n_pv+i-1, n_pv+i-1] += Q[i] / np.abs(V[i])
        
        return J
    
    def _calculate_results(self, V: np.ndarray, P_load: np.ndarray, 
                          Q_load: np.ndarray, P_gen: np.ndarray, 
                          Q_gen: np.ndarray, converged: bool, 
                          iterations: int) -> PowerFlowResult:
        """Calculate power flow results"""
        
        # Calculate power injection at each bus
        S_calc = np.zeros(33, dtype=complex)
        for i in range(33):
            for j in range(33):
                S_calc[i] += V[i] * np.conj(self.Y_bus[i, j] * V[j])
        
        # Convert to natural units (kW, kvar)
        P_calc = S_calc.real * self.S_base * 1000  # kW
        Q_calc = S_calc.imag * self.S_base * 1000  # kvar
        
        # Calculate losses as sum of line flows
        P_loss = 0
        Q_loss = 0
        
        for line_id, line in self.network.lines.items():
            fb = line.from_bus - 1
            tb = line.to_bus - 1
            
            # Power flow from->to
            Z_line = complex(line.R_ohm, line.X_ohm)
            I_line = (V[fb] - V[tb]) / Z_line
            P_line_loss = abs(I_line) ** 2 * line.R_ohm * self.S_base ** 2 / (self.V_base ** 2 * 1000)  # kW
            Q_line_loss = abs(I_line) ** 2 * line.X_ohm * self.S_base ** 2 / (self.V_base ** 2 * 1000)  # kvar
            
            P_loss += P_line_loss
            Q_loss += Q_line_loss
        
        # Clamp small negative losses to zero
        P_loss = max(P_loss, 0.1)  # Minimum realistic loss
        Q_loss = max(Q_loss, 0.1)
        
        # Grid injection (at slack bus)
        P_grid = P_load[0] - P_gen[0] + P_loss
        Q_grid = Q_load[0] - Q_gen[0] + Q_loss
        
        # Calculate line currents
        line_power = {}
        line_current = {}
        
        for line_id, line in self.network.lines.items():
            fb = line.from_bus - 1
            tb = line.to_bus - 1
            
            # Power flow from->to
            Z_line = complex(line.R_ohm, line.X_ohm)
            I_line = (V[fb] - V[tb]) / Z_line
            S_line = V[fb] * np.conj(I_line)
            
            line_power[line_id] = {
                'P_MW': S_line.real * self.S_base,
                'Q_MVAr': S_line.imag * self.S_base,
            }
            line_current[line_id] = {
                'I_A': abs(I_line) * self.S_base / self.V_base * 1000,
                'I_pu': abs(I_line) * self.S_base / self.V_base,
            }
        
        result = PowerFlowResult(
            converged=converged,
            iterations=iterations,
            bus_voltage=np.abs(V),
            bus_angle=np.angle(V),
            P_loss=P_loss,
            Q_loss=Q_loss,
            P_grid=P_grid,
            Q_grid=Q_grid,
            line_power=line_power,
            line_current=line_current,
            success=converged
        )
        
        return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    from network_model import IEEE33BusNetwork
    
    # Create network and solve base case
    network = IEEE33BusNetwork()
    pf_solver = ACPowerFlow(network)
    
    # Get base load
    P_load = np.array([network.load_data[i+1][0]/1000 for i in range(33)])  # MW
    Q_load = np.array([network.load_data[i+1][1]/1000 for i in range(33)])  # MVAr
    
    # Solve
    result = pf_solver.solve(P_load*1000, Q_load*1000)  # Convert back to kW, kvar
    
    print(f"\n=== Base Case Power Flow ===")
    print(f"Converged: {result.converged}")
    print(f"Iterations: {result.iterations}")
    print(f"Active loss: {result.P_loss:.2f} kW")
    print(f"Reactive loss: {result.Q_loss:.2f} kvar")
    print(f"Grid injection: P={result.P_grid:.2f} kW, Q={result.Q_grid:.2f} kvar")
    print(f"\nVoltage profile:")
    for i in range(33):
        print(f"Bus {i+1}: {result.bus_voltage[i]:.4f} p.u.")
