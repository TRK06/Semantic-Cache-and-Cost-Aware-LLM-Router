#!/usr/bin/env python3
"""Bounded API load test. Use only against environments you are authorized to test."""
import argparse, asyncio, json, statistics, time
from datetime import datetime, timezone
from pathlib import Path
import httpx

async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://localhost:8000')
    parser.add_argument('--tenant',default='load-test')
    parser.add_argument('--requests',type=int,default=100)
    parser.add_argument('--concurrency',type=int,default=10)
    parser.add_argument('--timeout',type=float,default=30)
    parser.add_argument('--out',default='data/load_test_report.json')
    args=parser.parse_args()
    if not 1<=args.requests<=10000: parser.error('--requests must be between 1 and 10000')
    if not 1<=args.concurrency<=500: parser.error('--concurrency must be between 1 and 500')
    sem=asyncio.Semaphore(args.concurrency); results=[]
    async with httpx.AsyncClient(timeout=args.timeout) as client:
        async def send(i):
            payload={'query':f'Load-test request variant {i%10}: explain semantic caching in one sentence','quality':'economy','use_cache':True}
            start=time.perf_counter()
            try:
                async with sem: response=await client.post(args.base_url.rstrip('/')+'/api/v1/query',headers={'X-Tenant-ID':args.tenant},json=payload)
                results.append({'status_code':response.status_code,'latency_ms':(time.perf_counter()-start)*1000,'cache_hit':response.json().get('cache_hit') if response.headers.get('content-type','').startswith('application/json') else None})
            except Exception as exc: results.append({'status_code':None,'latency_ms':(time.perf_counter()-start)*1000,'cache_hit':None,'error_type':type(exc).__name__})
        start=time.perf_counter(); await asyncio.gather(*(send(i) for i in range(args.requests))); elapsed=time.perf_counter()-start
    values=sorted(row['latency_ms'] for row in results); successes=sum(row['status_code'] is not None and 200<=row['status_code']<300 for row in results)
    report={'generated_at_utc':datetime.now(timezone.utc).isoformat(),'measurement_type':'observed_http_load_test','target':args.base_url,'tenant':args.tenant,'requests_sent':args.requests,'concurrency_limit':args.concurrency,'elapsed_seconds':elapsed,'requests_per_second':args.requests/elapsed if elapsed else 0,'successes':successes,'failures':args.requests-successes,'error_rate':(args.requests-successes)/args.requests,'cache_hits':sum(row['cache_hit'] is True for row in results),'latency_ms':{'p50':statistics.median(values) if values else None,'p95':values[int(.95*(len(values)-1))] if values else None,'mean':statistics.mean(values) if values else None},'raw_results':results,'note':'Observed client timings against configured target. Not a provider cost/quality benchmark; target must be authorized.'}
    target=Path(args.out); target.parent.mkdir(parents=True,exist_ok=True); target.write_text(json.dumps(report,indent=2)); print(json.dumps({k:v for k,v in report.items() if k!='raw_results'},indent=2))
if __name__=='__main__': asyncio.run(main())
