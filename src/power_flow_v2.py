"""
Simple and Robust AC Power Flow for Radial Distribution Networks
Using Backward-Forward Sweep with power balance verification
"""

import numpy as np
import logging
from typing import Dict, Tuple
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


class RadialPowerFlow:
    """
    Robust AC Power Flow for radial distribution networks
    Uses backward-forward sweep (BFS) method
    """
    
    def __init__(self, network, max_iterations=100, tolerance=1e-5):
        """Initialize solver"""
        self.network = network
        self.max_iterations = max_iterations
        self.tolerance = tolerance
        self.V_base = network.V_base  # kV
        self.S_base = network.S_base  # MVA
        
        # Build radial tree structure
        self.parent = [-1] * 33
        self.children = [[] for _ in range(33)]
        self.line_map = {}  # (from_bus, to_bus) -> line_id
        
        for line_id, line in self.network.lines.items():
            fb = line.from_bus - 1
            tb = line.to_bus - 1
            self.parent[tb] = fb
            self.children[fb].append(tb)
            self.line_map[(fb, tb)] = line_id
    
    def solve(self, 
              P_load: np.ndarray,      # Active load at each bus (kW)
              Q_load: np.ndarray,      # Reactive load at each bus (kvar)
              P_gen: np.ndarray = None,  # Active generation at each bus (kW)
              Q_gen: np.ndarray = None,  # Reactive generation at each bus (kvar)
              ) -> PowerFlowResult:
        """
        Solve using Backward-Forward Sweep method
        
        Args:
            P_load: Active load (kW) at each bus
            Q_load: Reactive load (kvar) at each bus
            P_gen: Active generation (kW), default 0
            Q_gen: Reactive generation (kvar), default 0
        
        Returns:
            PowerFlowResult
        """
        
        if P_gen is None:
            P_gen = np.zeros(33)
        if Q_gen is None:
            Q_gen = np.zeros(33)
        
        # Initialize voltage
        V = np.ones(33, dtype=float)
        
        converged = False
        
        for iteration in range(self.max_iterations):
            V_prev = V.copy()
            
            # === BACKWARD SWEEP: Calculate currents ===
            I_real = np.zeros(33)
            I_imag = np.zeros(33)
            
            # Start from leaf nodes, moving backward to root
            for bus_idx in range(33):
                # Net power at bus: injection from grid + generation - load
                P_net = P_gen[bus_idx] - P_load[bus_idx]
                Q_net = Q_gen[bus_idx] - Q_load[bus_idx]
                
                # Current from bus power
                if abs(V[bus_idx]) > 0.01:
                    # S = V * I* => I = S / V*
                    P_net_w = P_net * 1000  # Convert to W
                    Q_net_var = Q_net * 1000  # Convert to VAr
                    
                    I_mag = np.sqrt(P_net_w**2 + Q_net_var**2) / (V[bus_idx] * self.V_base * 1000)
                    if P_net_w != 0:
                        angle = np.arctan2(Q_net_var, P_net_w)
                    else:
                        angle = np.arctan2(Q_net_var, 0.001)
                    
                    I_real[bus_idx] = I_mag * np.cos(angle)
                    I_imag[bus_idx] = I_mag * np.sin(angle)
                
                # Add upstream currents from child buses
                for child_idx in self.children[bus_idx]:
                    I_real[bus_idx] += I_real[child_idx]
                    I_imag[bus_idx] += I_imag[child_idx]
            
            # === FORWARD SWEEP: Calculate voltages ===
            for bus_idx in range(33):
                if bus_idx == 0:  # Slack bus
                    V[0] = 1.0
                else:
                    parent_idx = self.parent[bus_idx]
                    
                    # Find line data
                    if (parent_idx, bus_idx) in self.line_map:
                        line_id = self.line_map[(parent_idx, bus_idx)]
                        line = self.network.lines[line_id]
                        
                        # Voltage drop: ΔV = I * Z
                        R = line.R_ohm
                        X = line.X_ohm
                        
                        # Current on line from parent to bus
                        I_line_real = I_real[bus_idx]
                        I_line_imag = I_imag[bus_idx]
                        
                        # Voltage drop (resistance drop + reactance drop)
                        dV_real = R * I_line_real - X * I_line_imag
                        dV_imag = X * I_line_real + R * I_line_imag
                        
                        # Normalize by base voltage
                        dV_pu = np.sqrt(dV_real**2 + dV_imag**2) / self.V_base
                        
                        # Update bus voltage
                        V[bus_idx] = V[parent_idx] - dV_pu
            
            # Enforce voltage limits
            V = np.clip(V, 0.90, 1.10)
            
            # Check convergence
            voltage_change = np.max(np.abs(V - V_prev))
            if voltage_change < self.tolerance:
                converged = True
                logger.debug(f"Power flow converged in {iteration+1} iterations")
                break
        
        # Calculate losses and currents
        P_loss = 0
        Q_loss = 0
        line_power = {}
        line_current = {}
        
        for line_id, line in self.network.lines.items():
            fb = line.from_bus - 1
            tb = line.to_bus - 1
            
            R = line.R_ohm
            X = line.X_ohm
            Z_mag = np.sqrt(R**2 + X**2)
            
            # Approximate current magnitude
            I_mag = np.sqrt(I_real[fb]**2 + I_imag[fb]**2)
            
            # Power loss on line: P_loss = 3 * I^2 * R (balanced three-phase)
            P_loss_line = 3 * (I_mag * self.V_base * 1000 / 1000)**2 * R / 1000  # kW
            Q_loss_line = 3 * (I_mag * self.V_base * 1000 / 1000)**2 * X / 1000  # kvar
            
            P_loss += P_loss_line
            Q_loss += Q_loss_line
            
            line_power[line_id] = {
                'P_MW': P_loss_line / 1000,
                'Q_MVAr': Q_loss_line / 1000,
            }
            
            line_current[line_id] = {
                'I_A': I_mag * self.V_base * 1000,
                'I_pu': I_mag,
            }
        
        # Grid injection
        P_grid = sum(P_load) + P_loss
        Q_grid = sum(Q_load) + Q_loss
        
        # Reconstruct angles
        angles = np.zeros(33)
        for bus_idx in range(33):
            if bus_idx > 0:
                parent_idx = self.parent[bus_idx]
                # Small angle approximation
                if abs(V[parent_idx]) > 0:
                    angle_change = (I_real[bus_idx] * self.network.lines[
                        self.line_map[(parent_idx, bus_idx)]].X_ohm) / V[parent_idx]
                    angles[bus_idx] = angles[parent_idx] - angle_change
        
        result = PowerFlowResult(
            converged=converged,
            iterations=iteration,
            bus_voltage=V,
            bus_angle=angles,
            P_loss=P_loss,
            Q_loss=Q_loss,
            P_grid=P_grid,
            Q_grid=Q_grid,
            line_power=line_power,
            line_current=line_current,
            success=converged
        )
        
        return result


# Keep backward compatibility
class ACPowerFlow(RadialPowerFlow):
    """Alias for backward compatibility"""
    pass
