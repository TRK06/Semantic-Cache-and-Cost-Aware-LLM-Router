import json, os, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_benchmark_report_is_generated_and_clearly_labeled(tmp_path):
 target=tmp_path/'benchmark_report.json'
 env={**os.environ,'BENCHMARK_OUTPUT':str(target),'BENCHMARK_MODE':'offline'}
 subprocess.run([sys.executable,str(ROOT/'scripts'/'benchmark.py')],cwd=ROOT,check=True,capture_output=True,text=True,env=env)
 report=json.loads(target.read_text())
 assert report['measurement_type']=='simulated_offline_mock_replay'
 assert report['provider_calls']==0
 assert set(report['results'])=={'A_large_every','B_small_every','C_semantic_cache_large_fallback','D_semantic_cache_cost_router','E_exact_cache_cost_router'}
 assert all(row['answer_correctness'] is None for row in report['results'].values())
 assert all(row['cache_precision'] is None and row['model_escalation_rate'] is None for row in report['results'].values())
