"""
Main Execution Script
Runs the complete DG and SCB allocation optimization workflow
"""

import numpy as np
import pandas as pd
import logging
from datetime import datetime
import os
from pathlib import Path
import json

# Import modules
from network_model import IEEE33BusNetwork
from power_flow import ACPowerFlow
from scenario_generator import ScenarioGenerator
from optimizer import DGSCBOptimizer
from economics import LifecycleCostAnalysis, PerformanceEvaluator, EconomicParameters

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('optimization.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class OptimizationPipeline:
    """Main pipeline for DG and SCB allocation optimization"""
    
    def __init__(self, results_dir: str = 'results'):
        """Initialize pipeline"""
        self.results_dir = Path(results_dir)
        self.results_dir.mkdir(exist_ok=True)
        
        self.network = None
        self.pf_solver = None
        self.scenario_gen = None
        self.dev_scenarios = None
        self.eval_scenarios = None
        self.optimizer = None
        
        self.timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        self.agentic_trace = []
        
        logger.info("=== Optimization Pipeline Initialized ===")
    
    def step1_network_setup(self):
        """Step 1: Initialize and verify IEEE 33-bus network"""
        logger.info("STEP 1: Network Setup and Verification")
        
        self.network = IEEE33BusNetwork()
        logger.info(f"Network created: {len(self.network.buses)} buses, "
                   f"{len(self.network.lines)} lines")
        
        # Verify base case
        self.pf_solver = ACPowerFlow(self.network)
        
        # Base load
        P_load = np.array([self.network.load_data[i+1][0]/1000 for i in range(33)])  # MW
        Q_load = np.array([self.network.load_data[i+1][1]/1000 for i in range(33)])  # MVAr
        
        result = self.pf_solver.solve(P_load*1000, Q_load*1000)
        
        logger.info(f"Base case power flow:")
        logger.info(f"  Converged: {result.converged}")
        logger.info(f"  Active loss: {result.P_loss:.2f} kW")
        logger.info(f"  Reactive loss: {result.Q_loss:.2f} kvar")
        logger.info(f"  Voltage range: {result.bus_voltage.min():.4f}-{result.bus_voltage.max():.4f} p.u.")
        
        self.agentic_trace.append({
            'step': 1,
            'timestamp': datetime.now().isoformat(),
            'description': 'Network setup and base case verification',
            'base_case_loss_kw': float(result.P_loss),
            'converged': result.converged,
        })
        
        return result
    
    def step2_scenario_generation(self, n_scenarios: int = 100):
        """Step 2: Generate development and evaluation scenarios"""
        logger.info(f"STEP 2: Scenario Generation ({n_scenarios} scenarios)")
        
        self.scenario_gen = ScenarioGenerator(
            self.network,
            pv_capacity_kw=800,
            wind_capacity_kw=400,
            scenario_seed=42
        )
        
        self.dev_scenarios, self.eval_scenarios = self.scenario_gen.create_scenarios(
            n_scenarios=n_scenarios,
            train_test_split=0.7
        )
        
        logger.info(f"Scenarios created:")
        logger.info(f"  Development: {len(self.dev_scenarios)} scenarios")
        logger.info(f"  Evaluation: {len(self.eval_scenarios)} scenarios")
        
        # Analyze scenario statistics
        avg_pv = np.mean([s['pv_power_kw'].mean() for s in self.dev_scenarios])
        avg_load_factor = np.mean([s['load_factor'].mean() for s in self.dev_scenarios])
        
        logger.info(f"  Avg PV power: {avg_pv:.1f} kW")
        logger.info(f"  Avg load factor: {avg_load_factor:.2f}")
        
        self.agentic_trace.append({
            'step': 2,
            'timestamp': datetime.now().isoformat(),
            'description': 'Scenario generation',
            'n_dev_scenarios': len(self.dev_scenarios),
            'n_eval_scenarios': len(self.eval_scenarios),
        })
    
    def step3_optimization(self, n_seeds: int = 3):
        """Step 3: Run PSO optimization with multiple seeds"""
        logger.info(f"STEP 3: Multi-Scenario PSO Optimization ({n_seeds} seeds)")
        
        # Weights for multi-objective optimization
        weights = (1/3, 1/3, 1/3)  # Equal weight to loss, voltage, cost
        
        economic_params = EconomicParameters()
        
        best_plans = []
        best_fitness = []
        
        for seed in range(n_seeds):
            logger.info(f"\nOptimization Run {seed+1}/{n_seeds} (seed={seed})")
            
            self.optimizer = DGSCBOptimizer(
                network=self.network,
                pf_solver=self.pf_solver,
                scenario_gen=self.scenario_gen,
                dev_scenarios=self.dev_scenarios,
                max_dg_units=5,
                max_scb_units=5,
                max_iterations=50,
                swarm_size=40,
                weights=weights
            )
            
            self.optimizer.set_random_seed(seed)
            
            best_x, iteration_history = self.optimizer.optimize()
            
            # Decode best plan
            dg_buses, dg_types, dg_power, scb_buses, scb_steps = self.optimizer.decode_plan(best_x)
            
            logger.info(f"  Best fitness: {self.optimizer.best_fitness_history[-1]:.4f}")
            logger.info(f"  DG units: {len(dg_buses)}")
            logger.info(f"  SCB units: {len(scb_buses)}")
            
            best_plans.append({
                'seed': seed,
                'plan': best_x,
                'dg_buses': dg_buses,
                'dg_types': dg_types,
                'dg_power': dg_power,
                'scb_buses': scb_buses,
                'scb_steps': scb_steps,
                'fitness': self.optimizer.best_fitness_history[-1],
                'history': iteration_history,
            })
            
            best_fitness.append(self.optimizer.best_fitness_history[-1])
        
        # Select best across seeds
        best_seed_idx = np.argmin(best_fitness)
        self.best_plan = best_plans[best_seed_idx]
        
        logger.info(f"\nBest plan selected from seed {best_seed_idx}")
        logger.info(f"  Fitness: {self.best_plan['fitness']:.4f}")
        
        self.agentic_trace.append({
            'step': 3,
            'timestamp': datetime.now().isoformat(),
            'description': 'PSO optimization',
            'n_seeds': n_seeds,
            'best_fitness': float(self.best_plan['fitness']),
        })
        
        return best_plans
    
    def step4_evaluation(self):
        """Step 4: Evaluate against comparative cases"""
        logger.info("STEP 4: Out-of-Sample Evaluation Against Benchmarks")
        
        evaluator = PerformanceEvaluator(
            self.network,
            self.pf_solver,
            self.scenario_gen
        )
        
        # Case C0: Base (uncompensated)
        logger.info("\nCase C0: Uncompensated Network")
        c0_result = evaluator.evaluate_case([], [], [], [], [], self.eval_scenarios, "C0")
        logger.info(f"  Annual loss: {c0_result['annual_loss_kwh']:,.0f} kWh")
        
        # Case C1: DG only
        logger.info("\nCase C1: DG-only")
        c1_result = evaluator.evaluate_case(
            self.best_plan['dg_buses'],
            self.best_plan['dg_types'],
            self.best_plan['dg_power'],
            [], [],  # No SCB
            self.eval_scenarios, "C1"
        )
        logger.info(f"  Annual loss: {c1_result['annual_loss_kwh']:,.0f} kWh")
        logger.info(f"  Loss reduction vs C0: {(1-c1_result['annual_loss_kwh']/c0_result['annual_loss_kwh'])*100:.1f}%")
        
        # Case C2: SCB only
        logger.info("\nCase C2: SCB-only")
        c2_result = evaluator.evaluate_case(
            [], [], [],
            self.best_plan['scb_buses'],
            self.best_plan['scb_steps'],
            self.eval_scenarios, "C2"
        )
        logger.info(f"  Annual loss: {c2_result['annual_loss_kwh']:,.0f} kWh")
        logger.info(f"  Loss reduction vs C0: {(1-c2_result['annual_loss_kwh']/c0_result['annual_loss_kwh'])*100:.1f}%")
        
        # Case C4: Joint DG+SCB (Proposed)
        logger.info("\nCase C4: Joint DG+SCB (Proposed)")
        c4_result = evaluator.evaluate_case(
            self.best_plan['dg_buses'],
            self.best_plan['dg_types'],
            self.best_plan['dg_power'],
            self.best_plan['scb_buses'],
            self.best_plan['scb_steps'],
            self.eval_scenarios, "C4"
        )
        logger.info(f"  Annual loss: {c4_result['annual_loss_kwh']:,.0f} kWh")
        logger.info(f"  Loss reduction vs C0: {(1-c4_result['annual_loss_kwh']/c0_result['annual_loss_kwh'])*100:.1f}%")
        logger.info(f"  Feasibility: {c4_result['feasibility_rate']*100:.1f}%")
        
        self.evaluation_results = {
            'C0': c0_result,
            'C1': c1_result,
            'C2': c2_result,
            'C4': c4_result,
        }
        
        self.agentic_trace.append({
            'step': 4,
            'timestamp': datetime.now().isoformat(),
            'description': 'Out-of-sample evaluation',
            'c0_loss_kwh': float(c0_result['annual_loss_kwh']),
            'c4_loss_kwh': float(c4_result['annual_loss_kwh']),
            'c4_reduction_pct': float((1-c4_result['annual_loss_kwh']/c0_result['annual_loss_kwh'])*100),
        })
        
        return self.evaluation_results
    
    def step5_sensitivity_analysis(self):
        """Step 5: Perform sensitivity analysis on economic parameters"""
        logger.info("STEP 5: Economic Sensitivity Analysis")
        
        lcc = LifecycleCostAnalysis()
        
        # Prepare capacity dict
        dg_cap_by_type = {}
        for dg_idx, dg_type in enumerate(self.best_plan['dg_types']):
            dg_cap_by_type[dg_type] = dg_cap_by_type.get(dg_type, 0) + self.best_plan['dg_power'][dg_idx]
        
        scb_cap = sum(self.best_plan['scb_steps']) * 50
        
        # Annual avoided loss
        c0_loss = self.evaluation_results['C0']['annual_loss_kwh']
        c4_loss = self.evaluation_results['C4']['annual_loss_kwh']
        avoided_loss = c0_loss - c4_loss
        
        logger.info(f"Annual avoided loss: {avoided_loss:,.0f} kWh")
        
        # LCC
        cost_breakdown, lcc_total, npb = lcc.calculate_lcc(dg_cap_by_type, scb_cap, avoided_loss/365)
        
        logger.info(f"\nLifecycle Cost Analysis (20 years):")
        logger.info(f"  Initial CapEx: {cost_breakdown['initial_capex_ugx']:,.0f} UGX")
        logger.info(f"  Total LCC: {cost_breakdown['total_lcc_ugx']:,.0f} UGX")
        logger.info(f"  Net Present Benefit: {cost_breakdown['net_present_benefit_ugx']:,.0f} UGX")
        logger.info(f"  Payback period: {cost_breakdown['payback_period_years']:.1f} years")
        
        self.agentic_trace.append({
            'step': 5,
            'timestamp': datetime.now().isoformat(),
            'description': 'Sensitivity analysis',
            'lcc_ugx': cost_breakdown['total_lcc_ugx'],
            'npb_ugx': cost_breakdown['net_present_benefit_ugx'],
        })
        
        return cost_breakdown
    
    def save_results(self):
        """Save all results to files"""
        logger.info("Saving results...")
        
        # Save agentic trace
        trace_file = self.results_dir / f'agentic_trace_{self.timestamp}.json'
        with open(trace_file, 'w') as f:
            json.dump(self.agentic_trace, f, indent=2)
        logger.info(f"Agentic trace saved: {trace_file}")
        
        # Save plan
        plan_file = self.results_dir / f'best_plan_{self.timestamp}.json'
        with open(plan_file, 'w') as f:
            json.dump({
                'dg_buses': [int(b) for b in self.best_plan['dg_buses']],
                'dg_types': self.best_plan['dg_types'],
                'dg_power_kw': [float(p) for p in self.best_plan['dg_power']],
                'scb_buses': [int(b) for b in self.best_plan['scb_buses']],
                'scb_steps': [int(s) for s in self.best_plan['scb_steps']],
            }, f, indent=2)
        logger.info(f"Best plan saved: {plan_file}")
        
        # Save evaluation results
        results_file = self.results_dir / f'evaluation_results_{self.timestamp}.json'
        # Convert numpy arrays to lists for JSON serialization
        eval_results_serializable = {}
        for case, data in self.evaluation_results.items():
            eval_results_serializable[case] = {
                k: (float(v) if isinstance(v, (np.floating, np.integer)) else v)
                for k, v in data.items() if k != 'economics'
            }
            eval_results_serializable[case]['economics'] = data['economics']
        
        with open(results_file, 'w') as f:
            json.dump(eval_results_serializable, f, indent=2)
        logger.info(f"Evaluation results saved: {results_file}")


def main():
    """Execute the full optimization pipeline"""
    
    logger.info("="*60)
    logger.info("IEEE 33-BUS DG AND SCB OPTIMAL ALLOCATION")
    logger.info("="*60)
    
    pipeline = OptimizationPipeline(results_dir='results')
    
    try:
        # Step 1: Network setup
        base_case = pipeline.step1_network_setup()
        
        # Step 2: Scenario generation
        pipeline.step2_scenario_generation(n_scenarios=50)
        
        # Step 3: Optimization
        plans = pipeline.step3_optimization(n_seeds=3)
        
        # Step 4: Evaluation
        evaluation = pipeline.step4_evaluation()
        
        # Step 5: Economics
        economics = pipeline.step5_sensitivity_analysis()
        
        # Save results
        pipeline.save_results()
        
        logger.info("="*60)
        logger.info("OPTIMIZATION COMPLETED SUCCESSFULLY")
        logger.info("="*60)
        
    except Exception as e:
        logger.error(f"Pipeline failed: {e}", exc_info=True)
        raise


if __name__ == "__main__":
    main()
