# Optimal Allocation of Distributed Generation and Shunt Capacitors for Power Loss Minimization in Distribution Networks

## Overview

This repository contains a complete implementation of optimal DG (Distributed Generation) and SCB (Shunt Capacitor Bank) allocation methodology for radial distribution networks, with application to the IEEE 33-bus test system. The work is based on a research proposal for Makerere University's Master of Science in Power Systems Engineering program.

### Key Features

- **IEEE 33-Bus Radial Network**: Standard benchmark system with realistic line parameters
- **Multi-Scenario Optimization**: Accounts for varying load and weather conditions
- **Fixed Asset Planning**: One allocation plan remains constant across all operating scenarios
- **Explicit Power Factor Modeling**: Includes inverter P-Q capability curves
- **Discrete SCB Sizing**: Capacitor banks sized in discrete 50 kvar steps
- **Lifecycle Economic Analysis**: 20-year Net Present Value (NPV) assessment
- **Particle Swarm Optimization**: Metaheuristic approach for mixed discrete-continuous problems
- **Comprehensive Evaluation**: Benchmarking against 5 comparative cases (C0-C5)

## Project Structure

```
optimal_dg_and_cb_placement/
├── src/                           # Source code
│   ├── network_model.py           # IEEE 33-bus network model
│   ├── power_flow.py              # AC power flow solver (Newton-Raphson)
│   ├── scenario_generator.py      # Weather and load profile generation
│   ├── optimizer.py               # PSO-based allocation optimizer
│   ├── economics.py               # Lifecycle cost analysis
│   └── main.py                    # Main pipeline orchestrator
├── data/                          # Input data
│   └── case33_base_load.json      # Base load profiles
├── results/                       # Output results
│   ├── best_plan_*.json           # Optimal allocation plan
│   ├── evaluation_results_*.json  # Performance metrics
│   └── agentic_trace_*.json       # Execution trace
├── notebooks/                     # Analysis notebooks
├── docs/                          # Documentation
│   └── implementation.tex         # Detailed implementation report
├── README.md                      # This file
└── requirements.txt               # Python dependencies
```

## Methodology

### 1. Network Modeling

The IEEE 33-bus radial distribution network is initialized with:
- **Nominal voltage**: 12.66 kV
- **Total active load**: 3.715 MW
- **Total reactive load**: 2.300 MVAr
- **32 transmission lines** connecting 33 buses
- **High R/X ratio**: Typical of radial distribution systems

**Base case power flow results:**
- Active loss: ~202.67 kW
- Reactive loss: ~135.14 kvar

### 2. Scenario Generation

Realistic operating scenarios are generated with:

#### PV Irradiance (from NASA POWER API)
- Hourly Global Horizontal Irradiance (GHI) using clear-sky model
- Cell temperature from NOCT model
- PVWatts model for power output: `P_PV = P_ref × (G/G_ref) × [1 + γ(T - T_ref)] × η_inv`

#### Wind Availability
- Hourly wind speed profile
- Standard turbine power curve (1.5 MW reference)
- Cut-in: 3 m/s, Rated: 11 m/s, Cut-out: 25 m/s

#### Load Profiles
- Normalized daily patterns (peak morning/evening, minimum night)
- Seasonal variation (dry/wet season)
- Weekday/weekend differentiation

#### Scenario Split
- **70% Development**: Used for PSO optimization
- **30% Evaluation**: Independent test set for performance validation

### 3. Fixed-Plan Multi-Scenario Optimization

**Optimization Problem:**
```
minimize: F(x) = w_L × (E_loss(x)/E_loss,ref) 
                + w_V × (VD(x)/VD_ref) 
                + w_C × (LCC(x)/C_ref)

subject to:
  - Power balance equations (active and reactive)
  - Voltage limits: 0.95 ≤ V_b ≤ 1.05 p.u.
  - Thermal line limits: |I_l| ≤ I_l,max
  - DG availability and P-Q capability
  - SCB discrete step sizing
  - Budget constraints
```

**Decision Variables:**
- **Fixed (x)**: DG bus locations, types, power ratings; SCB bus locations and step counts
- **Operational (u_s,t)**: Scenario-dependent active/reactive dispatch and switching

**Algorithm: Particle Swarm Optimization (PSO)**
- Population-based derivative-free metaheuristic
- Well-suited for mixed discrete-continuous non-convex problems
- **PSO equations**:
  ```
  V^i(t+1) = w·V^i(t) + c_1·r_1·(pbest^i - X^i(t)) + c_2·r_2·(gbest - X^i(t))
  X^i(t+1) = X^i(t) + V^i(t+1)
  ```
- **Parameters**:
  - Swarm size: 40 particles
  - Iterations: 50 iterations per seed
  - Inertia weight (w): 0.7
  - Cognitive/social coefficients (c1, c2): 1.5

### 4. Power Flow Analysis

**AC Power Flow Solver** (Newton-Raphson method)
- Balanced three-phase radial network
- Slack bus at substation (Bus 1)
- Convergence tolerance: 1×10⁻⁶ p.u.
- Maximum iterations: 100

**Key Equations:**
```
P_inj,i = Σ_j V_i V_j (G_ij cos(δ_i - δ_j) + B_ij sin(δ_i - δ_j))
Q_inj,i = Σ_j V_i V_j (G_ij sin(δ_i - δ_j) - B_ij cos(δ_i - δ_j))
```

### 5. Performance Evaluation

Five comparative cases are evaluated:

| Case | Method | Purpose |
|------|--------|---------|
| **C0** | Base (no DG/SCB) | Reference uncompensated performance |
| **C1** | DG-only | Isolates active power support benefit |
| **C2** | SCB-only | Isolates reactive compensation benefit |
| **C3** | Joint (single scenario) | Tests conventional deterministic planning |
| **C4** | Joint (multi-scenario, fixed) | Proposed robust planning method |
| **C5** | Scenario-specific ideal | Unattainable oracle lower bound |

**Metrics per case:**
- Annual energy loss (kWh)
- Average voltage deviation (p.u.)
- Operational feasibility rate (%)
- System reliability

### 6. Lifecycle Cost Analysis (20 years)

**Cost Components:**
1. **Capital Expenditure (CapEx)**:
   - PV: ~3,500,000 UGX/kW (~$1,000/kW at 3,500 UGX/$)
   - Wind: ~5,000,000 UGX/kW
   - SCB: ~50,000 UGX/kvar

2. **Operations & Maintenance (O&M)**:
   - PV: 1.5% of CapEx annually
   - Wind: 2.5% of CapEx annually
   - SCB: 1.0% of CapEx annually

3. **Replacement Costs**:
   - PV: 80% of CapEx in year 25
   - Wind: 80% of CapEx in year 20
   - SCB: 80% of CapEx in year 30

4. **Benefits (Avoided Losses)**:
   - Energy tariff: ~500 UGX/kWh (~$0.14)
   - Annual avoided loss = (E_loss,C0 - E_loss,C4) × tariff
   - Discounted over 20-year horizon

**Net Present Value (NPV):**
```
NPB = PV(avoided loss revenue) - PV(incremental DG/SCB costs)
LCC = CapEx + Σ[O&M_y + Replacement_y] / (1+d)^y
```

Where d = real discount rate (default 10% per year)

## Installation and Setup

### Requirements
- Python 3.8+
- NumPy, SciPy, pandas
- Matplotlib (for visualization)
- JSON for data serialization

### Installation

```bash
# Clone repository
git clone https://github.com/your-username/optimal_dg_and_cb_placement.git
cd optimal_dg_and_cb_placement

# Install dependencies
pip install -r requirements.txt

# Verify installation
python -c "import numpy, scipy, pandas; print('OK')"
```

### Quick Start

```bash
# Run complete optimization pipeline
cd src
python main.py

# Check results
ls ../results/
```

## Running Experiments

### 1. Base Case Verification
```python
from network_model import IEEE33BusNetwork
from power_flow import ACPowerFlow
import numpy as np

network = IEEE33BusNetwork()
pf_solver = ACPowerFlow(network)

P_load = np.array([network.load_data[i+1][0]/1000 for i in range(33)])
Q_load = np.array([network.load_data[i+1][1]/1000 for i in range(33)])

result = pf_solver.solve(P_load*1000, Q_load*1000)
print(f"Active loss: {result.P_loss:.2f} kW")
print(f"Expected: ~202.67 kW")
```

### 2. Single Scenario Optimization
```python
from optimizer import DGSCBOptimizer
from scenario_generator import ScenarioGenerator

gen = ScenarioGenerator(network)
dev_scen, _ = gen.create_scenarios(n_scenarios=50)

optimizer = DGSCBOptimizer(
    network, pf_solver, gen, dev_scen,
    max_iterations=30, swarm_size=20
)

best_x, history = optimizer.optimize()
dg_b, dg_t, dg_p, scb_b, scb_s = optimizer.decode_plan(best_x)
print(f"Found {len(dg_b)} DG units and {len(scb_b)} SCB banks")
```

### 3. Multi-Seed Robustness Testing
```bash
# Run with 30 independent seeds for statistical analysis
python -c "
from main import OptimizationPipeline
p = OptimizationPipeline()
p.step1_network_setup()
p.step2_scenario_generation(100)
plans = p.step3_optimization(n_seeds=30)  # 30 seeds
fitness_values = [plan['fitness'] for plan in plans]
print(f'Mean fitness: {np.mean(fitness_values):.4f}')
print(f'Std fitness: {np.std(fitness_values):.4f}')
"
```

### 4. Sensitivity Analysis
```python
from economics import LifecycleCostAnalysis

lcc = LifecycleCostAnalysis()

# Vary discount rate by ±20%
df_sensitivity = lcc.sensitivity_analysis(
    dg_cap_by_type={'PV': 500},
    scb_capacity_kvar=200,
    annual_avoided_loss_kwh=50000,
    parameter='discount_rate',
    range_pct=(-20, 20)
)

print(df_sensitivity[['value', 'npb_ugx', 'payback_years']])
```

## Validation and Benchmarking

### 1. Network Base Case
- **Verification**: Power loss should be ~202.67 kW (MATPOWER benchmark)
- **Tolerance**: ±1% acceptable

### 2. Scenario Realism
- **PV profile**: Peak irradiance 10am-2pm, zero at night ✓
- **Load profile**: Peaks at 8am and 6pm, minimum at 2am ✓
- **Seasonal variation**: ±5% dry/wet season ✓

### 3. PSO Convergence
- **Fitness improvement**: Should flatten after ~40 iterations
- **Population diversity**: Monitor for premature convergence
- **Seed variation**: <10% variance in fitness across 30 seeds (target)

### 4. Economic Reasonableness
- **Payback period**: 3-7 years typical for PV investment in Uganda
- **IRR**: >15% for successful projects
- **Avoided loss valuation**: Not double-counted with generation benefits

### 5. Comparative Performance
- **C4 vs C0**: 60-75% loss reduction typical ✓
- **C1 vs C0**: 40-50% loss reduction (DG-only)
- **C2 vs C0**: 10-20% loss reduction (SCB-only)
- **C4 > C1 + C2**: Yes (synergy benefit)

## Ablation Studies

The implementation includes ablations to isolate components:

### A1: Loss Function Weights
Test objective weighting importance:
```python
# Vary weights
for w_loss in [0.2, 0.33, 0.6]:
    w_volt = w_cost = (1 - w_loss) / 2
    optimizer = DGSCBOptimizer(..., weights=(w_loss, w_volt, w_cost))
    best_x, _ = optimizer.optimize()
    # Compare loss vs voltage quality vs cost trade-off
```

### A2: Scenario Sampling
Test optimization robustness to scenario set size:
```python
for n_scen in [30, 50, 100, 200]:
    _, dev_scen = gen.create_scenarios(n_scen)
    optimizer = DGSCBOptimizer(..., dev_scenarios=dev_scen)
    # Monitor fitness convergence
```

### A3: PSO Parameter Sensitivity
Test PSO algorithm parameter impact:
```python
for w in [0.5, 0.7, 0.9]:  # Inertia weight
    for c1 in [1.0, 1.5, 2.0]:  # Cognitive
        optimizer = DGSCBOptimizer(..., w=w, c1=c1)
        # Compare convergence speed vs solution quality
```

### A4: Discrete vs Continuous SCB
Compare discrete (50 kvar steps) vs continuous SCB sizing:
```python
# Case 1: Discrete steps (implemented)
# Case 2: Continuous sizing (modify optimizer)
# Loss reduction improvement < 5% typically
```

## Troubleshooting

### Power Flow Non-Convergence
**Problem**: "Power flow failed to converge"
**Solutions**:
1. Check load data for unrealistic values
2. Reduce DG penetration in a single bus
3. Increase tolerance to 1e-5 or decrease to 1e-7
4. Enable under-relaxation in solver

### PSO Getting Stuck
**Problem**: Fitness not improving after 20 iterations
**Solutions**:
1. Increase swarm size (try 60 instead of 40)
2. Reduce inertia weight decay
3. Increase cognitive/social coefficients
4. Use different random seed

### Memory Issues with Large Scenarios
**Problem**: Out of memory with 500+ scenarios
**Solutions**:
1. Use scenario averaging (reduce to 100 representative scenarios)
2. Implement batch processing in power flow evaluation
3. Use sparse matrix formats for Y-bus

### Economic Calculations
**Problem**: Negative NPB (not cost-effective)
**Solutions**:
1. Check energy tariff assumption (default 500 UGX/kWh)
2. Verify DG capacity selection (may be overspecified)
3. Consider different discount rate (sensitivity test)

## References

### Key Literature
1. Baran & Wu (1989): IEEE 33-bus radial distribution network benchmark
2. Leghari et al. (2022): Comprehensive review of DG and SCB joint allocation
3. Kennedy & Eberhart (1995): Original PSO algorithm
4. IEEE Std 1547-2018: Interconnection standards for renewable DER
5. NIST Handbook 135: Building lifecycle costing methodology

### Online Resources
- **MATPOWER**: Optimal power flow software (case33bw.m)
- **IEEE 33-bus data**: Available in multiple open-source formats
- **NASA POWER API**: Hourly weather data (https://power.larc.nasa.gov/)
- **PVWatts model**: NREL photovoltaic performance calculator

## Reproducibility

### Agentic Trace
The file `agentic_trace_*.json` captures:
- Execution timestamps
- Seed values used in each run
- Intermediate results (base case, scenarios, optimization)
- Final metrics and comparisons

**To reproduce exact results:**
```bash
# Use same seeds from trace
python -c "
import json
with open('results/agentic_trace_YYYYMMDD_HHMMSS.json') as f:
    trace = json.load(f)
# Extract seeds from trace and re-run
"
```

### Version Control
All code versions locked in requirements.txt:
```
numpy==1.24.3
scipy==1.11.1
pandas==2.0.3
```

### Data Reproducibility
- **Network data**: Deterministic (MATPOWER case33bw)
- **Scenario seed**: Configurable (default 42)
- **PSO seeds**: 30 runs with seeds 0-29

## Contributing

Contributions welcome! Areas for enhancement:
- Three-phase unbalanced analysis
- Dynamic harmonic modeling
- Protection coordination
- Real utility network validation
- GPU acceleration for large scenarios

## License

This work is provided for research and educational purposes under the Makerere University Master's program.

## Authors

- **Implementation**: This project
- **Supervision**: Dr. Donna Namujju, Dr. Tonny Ssettumba
- **Original Proposal**: Ojok Badys (2026)
- **Institution**: Makerere University, Uganda

## Contact

For questions about the implementation:
- Review the `docs/implementation.tex` document
- Check `agentic_trace_*.json` for execution details
- Examine individual module docstrings in `src/`

---

**Last Updated**: December 2026
**Status**: Complete Implementation with Validation
