"""
IEEE 33-Bus Distribution Network Model
Implements the balanced radial test system with AC power flow
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Dict, Tuple, List
import logging

logger = logging.getLogger(__name__)


@dataclass
class BusData:
    """Bus data structure for IEEE 33-bus network"""
    bus_num: int
    base_P_MW: float
    base_Q_MVAr: float
    V_min: float = 0.95
    V_max: float = 1.05
    V_ref: float = 1.0
    bus_type: int = 1  # 1=load, 0=source


@dataclass
class LineData:
    """Line data structure for IEEE 33-bus network"""
    from_bus: int
    to_bus: int
    R_ohm: float
    X_ohm: float
    I_max_A: float
    line_id: int


class IEEE33BusNetwork:
    """
    IEEE 33-Bus Radial Distribution Network
    Reference: Baran & Wu (1989), MATPOWER case33bw
    
    Network characteristics:
    - Nominal voltage: 12.66 kV
    - Total active load: 3.715 MW
    - Total reactive load: 2.300 MVAr
    - Base case losses: ~202.67 kW active, ~135.14 kvar reactive
    - Radial topology with 32 branches
    """
    
    def __init__(self):
        self.V_base = 12.66  # kV
        self.S_base = 100.0  # MVA
        self.Z_base = self.V_base ** 2 / self.S_base  # ohm
        self.I_base = self.S_base / self.V_base  # kA
        
        self.buses = {}
        self.lines = {}
        self.load_data = {}
        
        self._init_buses()
        self._init_lines()
        self._init_base_load()
        
    def _init_buses(self):
        """Initialize 33 buses with load data"""
        # Bus load profile from MATPOWER case33bw (in kW, kvar)
        loads = {
            1: (0.0, 0.0),
            2: (100, 60),
            3: (90, 40),
            4: (120, 80),
            5: (60, 30),
            6: (60, 20),
            7: (200, 100),
            8: (200, 100),
            9: (60, 20),
            10: (60, 20),
            11: (45, 30),
            12: (60, 35),
            13: (60, 35),
            14: (120, 80),
            15: (60, 10),
            16: (60, 20),
            17: (60, 20),
            18: (90, 40),
            19: (90, 40),
            20: (90, 40),
            21: (90, 40),
            22: (90, 40),
            23: (90, 50),
            24: (420, 200),
            25: (420, 200),
            26: (60, 25),
            27: (60, 25),
            28: (60, 20),
            29: (120, 70),
            30: (200, 600),
            31: (150, 70),
            32: (210, 100),
            33: (60, 40),
        }
        
        for bus_num in range(1, 34):
            P_kW, Q_kvar = loads.get(bus_num, (0.0, 0.0))
            bus = BusData(
                bus_num=bus_num,
                base_P_MW=P_kW / 1000.0,
                base_Q_MVAr=Q_kvar / 1000.0,
            )
            self.buses[bus_num] = bus
            self.load_data[bus_num] = (P_kW, Q_kvar)
    
    def _init_lines(self):
        """Initialize 32 transmission lines (radial feeder)"""
        # Line data from MATPOWER case33bw (R and X in ohm)
        line_data = [
            (1, 2, 0.0922, 0.0470, 400),
            (2, 3, 0.4930, 0.2511, 400),
            (3, 4, 0.3660, 0.1864, 400),
            (4, 5, 0.3811, 0.1941, 400),
            (5, 6, 0.8190, 0.7070, 400),
            (6, 7, 0.1872, 0.6188, 400),
            (7, 8, 0.7114, 0.2351, 400),
            (8, 9, 1.0300, 0.7400, 400),
            (9, 10, 1.0440, 0.7400, 400),
            (10, 11, 0.1966, 0.0650, 400),
            (11, 12, 0.3744, 0.1238, 400),
            (12, 13, 1.4680, 1.1550, 400),
            (13, 14, 0.5416, 0.7129, 400),
            (14, 15, 0.5910, 0.7837, 400),
            (15, 16, 0.7463, 0.5450, 400),
            (16, 17, 1.2890, 1.7210, 400),
            (17, 18, 0.7320, 0.5740, 400),
            (2, 19, 0.1640, 0.1565, 400),
            (19, 20, 1.5042, 1.3554, 400),
            (20, 21, 0.4095, 0.4784, 400),
            (21, 22, 0.7089, 0.9373, 400),
            (3, 23, 0.4512, 0.3083, 400),
            (23, 24, 0.8980, 0.7091, 400),
            (24, 25, 0.8960, 0.7011, 400),
            (6, 26, 0.2080, 0.1233, 400),
            (26, 27, 0.3744, 0.0870, 400),
            (27, 28, 0.0047, 0.0047, 400),
            (28, 29, 0.3050, 0.3680, 400),
            (29, 30, 0.2410, 0.2156, 400),
            (30, 31, 0.2093, 0.1034, 400),
            (31, 32, 0.2129, 0.1038, 400),
            (32, 33, 0.6027, 0.4528, 400),
        ]
        
        for line_id, (fb, tb, r, x, i_max) in enumerate(line_data, 1):
            line = LineData(
                from_bus=fb,
                to_bus=tb,
                R_ohm=r,
                X_ohm=x,
                I_max_A=i_max,
                line_id=line_id
            )
            self.lines[line_id] = line
    
    def _init_base_load(self):
        """Calculate total base load"""
        total_P = sum(load[0] for load in self.load_data.values()) / 1000.0  # MW
        total_Q = sum(load[1] for load in self.load_data.values()) / 1000.0  # MVAr
        logger.info(f"Base load: P={total_P:.3f} MW, Q={total_Q:.3f} MVAr")
        self.total_P_base_MW = total_P
        self.total_Q_base_MVAr = total_Q
    
    def get_line_impedance(self, line_id: int) -> complex:
        """Get line impedance in ohms"""
        line = self.lines[line_id]
        return complex(line.R_ohm, line.X_ohm)
    
    def get_bus_load(self, bus_num: int) -> Tuple[float, float]:
        """Get base load at bus (kW, kvar)"""
        return self.load_data.get(bus_num, (0.0, 0.0))
    
    def get_line_data(self) -> pd.DataFrame:
        """Return line data as DataFrame for analysis"""
        data = []
        for line_id, line in self.lines.items():
            data.append({
                'line_id': line_id,
                'from_bus': line.from_bus,
                'to_bus': line.to_bus,
                'R_ohm': line.R_ohm,
                'X_ohm': line.X_ohm,
                'I_max_A': line.I_max_A
            })
        return pd.DataFrame(data)
    
    def get_bus_data(self) -> pd.DataFrame:
        """Return bus data as DataFrame"""
        data = []
        for bus_num, bus in self.buses.items():
            P_kW, Q_kvar = self.load_data[bus_num]
            data.append({
                'bus_num': bus_num,
                'P_load_kW': P_kW,
                'Q_load_kvar': Q_kvar,
                'V_min': bus.V_min,
                'V_max': bus.V_max,
            })
        return pd.DataFrame(data)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # Test network initialization
    network = IEEE33BusNetwork()
    print("\nIEEE 33-Bus Network Initialized")
    print(f"Voltage base: {network.V_base} kV")
    print(f"Power base: {network.S_base} MVA")
    print(f"Total buses: {len(network.buses)}")
    print(f"Total lines: {len(network.lines)}")
    print(f"\nBus data sample:")
    print(network.get_bus_data().head(10))
    print(f"\nLine data sample:")
    print(network.get_line_data().head(10))
