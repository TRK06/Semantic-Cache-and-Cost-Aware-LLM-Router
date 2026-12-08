#!/usr/bin/env python3
"""Compare embedding and CrossEncoder intent signals on disjoint labeled splits.

Thresholds are selected only on the calibration split to maximize candidate hit
coverage subject to minimum calibration precision. A conservative explicit
opposite-action/source-destination guard is measured separately and applied by
the runtime cache before semantic reuse.
"""
from __future__ import annotations
import argparse, json, sys, time, math
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from app.cache.embeddings import preprocess_embedding_text
from app.cache.intent_safety import detect_intent_conflict
DEFAULT_CAL=ROOT/'data'/'semantic_match_calibration.json'
DEFAULT_EVAL=ROOT/'data'/'semantic_match_final_evaluation.json'
DEFAULT_EXTRA_EVAL=ROOT/'data'/'semantic_match_additional_final_evaluation.json'
DEFAULT_RAW=ROOT/'data'/'semantic_match_raw_scores_extended.json'
DEFAULT_SUMMARY=ROOT/'data'/'semantic_match_comparison_extended.json'

def canonical_text(text:str)->str:
    return ' '.join(text.casefold().split())

def wilson_interval(successes:int,total:int,z:float=1.959963984540054):
    """Two-sided 95% Wilson score interval for a pair-level proportion."""
    if total<=0:return None
    p=successes/total; z2=z*z; denominator=1+z2/total
    center=(p+z2/(2*total))/denominator
    half=z*math.sqrt(p*(1-p)/total+z2/(4*total*total))/denominator
    lower=0.0 if successes==0 else max(0.0,center-half)
    upper=1.0 if successes==total else min(1.0,center+half)
    return [lower,upper]

def load_split(path:Path,expected_split:str):
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('split')!=expected_split: raise ValueError(f'{path} must declare split={expected_split!r}')
    pairs=data.get('pairs')
    if not isinstance(pairs,list) or not pairs: raise ValueError(f'{path}: pairs must be non-empty')
    ids=set(); texts=set()
    for pair in pairs:
        if not isinstance(pair.get('id'),str) or pair['id'] in ids: raise ValueError(f'{path}: invalid or duplicate pair id')
        ids.add(pair['id'])
        if pair.get('label') not in (0,1) or not pair.get('query_a','').strip() or not pair.get('query_b','').strip(): raise ValueError(f'{path}: invalid pair {pair}')
        texts.update((canonical_text(pair['query_a']),canonical_text(pair['query_b'])))
    return data,texts

def metric_row(pairs,decisions):
    y=[p['label'] for p in pairs]; tp=sum(a==1 and d for a,d in zip(y,decisions)); fp=sum(a==0 and d for a,d in zip(y,decisions))
    tn=sum(a==0 and not d for a,d in zip(y,decisions)); fn=sum(a==1 and not d for a,d in zip(y,decisions)); n=len(y)
    return {'pairs':n,'tp':tp,'fp':fp,'tn':tn,'fn':fn,'precision':tp/(tp+fp) if tp+fp else 0.0,
      'recall':tp/(tp+fn) if tp+fn else 0.0,'false_positive_rate':fp/(fp+tn) if fp+tn else 0.0,
      'cache_hit_coverage':sum(decisions)/n if n else 0.0,'cache_hits_predicted':sum(decisions),
      'confidence_intervals_95':{'precision':wilson_interval(tp,tp+fp),'recall':wilson_interval(tp,tp+fn),
        'false_positive_rate':wilson_interval(fp,fp+tn),'cache_hit_coverage':wilson_interval(sum(decisions),n)},
      'confidence_interval_method':'Wilson score intervals; pair-level Bernoulli counts; 95% two-sided; pairs are not traffic-weighted.'}

def ensure_disjoint_splits(named_splits):
    seen={}
    for name,texts in named_splits:
        for text in texts:
            if text in seen:
                raise ValueError(f"Normalized query-text overlap between {seen[text]!r} and {name!r}: {text!r}")
            seen[text]=name

def ranking_stats(pairs,scores):
    positive=[float(s) for p,s in zip(pairs,scores) if p['label']==1]
    negative=[float(s) for p,s in zip(pairs,scores) if p['label']==0]
    if not positive or not negative:return {'positive_mean':None,'negative_mean':None,'pairwise_auc':None}
    wins=sum(1.0 if pos>neg else .5 if pos==neg else 0.0 for pos in positive for neg in negative)
    return {'positive_mean':sum(positive)/len(positive),'negative_mean':sum(negative)/len(negative),
      'pairwise_auc':wins/(len(positive)*len(negative)),'positive_min':min(positive),'negative_max':max(negative)}

def select_threshold(pairs,scores,minimum_precision,eligible=None):
    if eligible is None: eligible=[True]*len(pairs)
    if len(pairs)!=len(scores) or len(pairs)!=len(eligible): raise ValueError('pairs, scores, eligible must have equal lengths')
    values=sorted({float(score) for score,ok in zip(scores,eligible) if ok},reverse=True)
    candidates=[]
    for threshold in values:
        decisions=[bool(ok and float(score)>=threshold) for score,ok in zip(scores,eligible)]
        metrics=metric_row(pairs,decisions)
        if metrics['cache_hits_predicted'] and metrics['precision']>=minimum_precision:
            candidates.append((metrics['cache_hit_coverage'],threshold,metrics))
    if not candidates:
        return {'threshold':None,'selection':'no_nonzero_coverage_threshold_met_precision_target','calibration_metrics':metric_row(pairs,[False]*len(pairs))}
    _,threshold,metrics=max(candidates,key=lambda row:(row[0],row[1]))
    return {'threshold':threshold,'selection':f'maximum calibration hit coverage at precision >= {minimum_precision:.3f}','calibration_metrics':metrics}

def per_category(pairs,decisions):
    out={}
    for cat in sorted({p.get('category','uncategorized') for p in pairs}):
        indices=[i for i,p in enumerate(pairs) if p.get('category','uncategorized')==cat]
        out[cat]=metric_row([pairs[i] for i in indices],[decisions[i] for i in indices])
    return out

def no_conflict_mask(pairs):
    return [detect_intent_conflict(p['query_a'],p['query_b']) is None for p in pairs]

def evaluate_model(model_id,cal_data,eval_data,batch_size):
    from sentence_transformers import SentenceTransformer
    t0=time.perf_counter(); model=SentenceTransformer(model_id,device='cpu'); load_s=time.perf_counter()-t0
    t0=time.perf_counter(); all_pairs=cal_data['pairs']+eval_data['pairs']
    texts=list(dict.fromkeys(preprocess_embedding_text(s) for pair in all_pairs for s in (pair['query_a'],pair['query_b'])))
    vectors=model.encode(texts,batch_size=batch_size,show_progress_bar=False,normalize_embeddings=True,convert_to_numpy=True)
    encode_s=time.perf_counter()-t0; lookup={text:vectors[i] for i,text in enumerate(texts)}
    import numpy as np
    def scores(pairs): return [float(np.dot(lookup[preprocess_embedding_text(p['query_a'])],lookup[preprocess_embedding_text(p['query_b'])])) for p in pairs]
    cal_scores=scores(cal_data['pairs']); eval_scores=scores(eval_data['pairs']); del model,vectors,lookup
    return {'model':model_id,'load_seconds':load_s,'encode_seconds':encode_s,'unique_texts_encoded':len(texts),
      'mean_encode_ms_per_text':encode_s*1000/max(1,len(texts)),'calibration_scores':cal_scores,'evaluation_scores':eval_scores}

def evaluate_cross_encoder(model_id,cal_data,eval_data,batch_size):
    from sentence_transformers import CrossEncoder
    t0=time.perf_counter(); model=CrossEncoder(model_id,device='cpu'); load_s=time.perf_counter()-t0
    def score(pairs):
        inputs=[(preprocess_embedding_text(p['query_a']),preprocess_embedding_text(p['query_b'])) for p in pairs]
        start=time.perf_counter(); values=model.predict(inputs,batch_size=batch_size,show_progress_bar=False); elapsed=time.perf_counter()-start
        return [float(value) for value in values],elapsed
    cal_scores,cal_s=score(cal_data['pairs']); eval_scores,eval_s=score(eval_data['pairs']); del model
    return {'model':model_id,'load_seconds':load_s,'calibration_score_seconds':cal_s,'evaluation_score_seconds':eval_s,
      'calibration_ms_per_pair':cal_s*1000/len(cal_scores),'evaluation_ms_per_pair':eval_s*1000/len(eval_scores),
      'calibration_scores':cal_scores,'evaluation_scores':eval_scores}

def run(calibration,evaluation,minimum_precision=.90,batch_size=32,embedding_threshold=.88,cross_reference_threshold=.80):
    cal,cal_texts=calibration; ev,eval_texts=evaluation
    overlap=cal_texts & eval_texts
    if overlap: raise ValueError(f'Calibration and evaluation sets share {len(overlap)} query texts; split is contaminated')
    cal_guard=no_conflict_mask(cal['pairs']); eval_guard=no_conflict_mask(ev['pairs'])
    models={}
    for model_id in ('sentence-transformers/all-MiniLM-L6-v2','sentence-transformers/all-mpnet-base-v2'):
        models[model_id]=evaluate_model(model_id,cal,ev,batch_size)
    cross_id='cross-encoder/stsb-roberta-base'; cross=evaluate_cross_encoder(cross_id,cal,ev,batch_size)
    model_results={}
    for model_id,result in models.items():
        cal_scores=result['calibration_scores']; eval_scores=result['evaluation_scores']
        chosen=select_threshold(cal['pairs'],cal_scores,minimum_precision,cal_guard)
        cal_fixed_raw=[s>=embedding_threshold for s in cal_scores]
        cal_fixed_guard=[ok and s>=embedding_threshold for s,ok in zip(cal_scores,cal_guard)]
        fixed_raw=[s>=embedding_threshold for s in eval_scores]
        fixed_guard=[ok and s>=embedding_threshold for s,ok in zip(eval_scores,eval_guard)]
        chosen_eval=[ok and chosen['threshold'] is not None and s>=chosen['threshold'] for s,ok in zip(eval_scores,eval_guard)]
        model_results[model_id]={'signal':'normalized-vector cosine similarity','fixed_baseline_threshold':embedding_threshold,
          'score_separation':{'calibration':ranking_stats(cal['pairs'],cal_scores),'evaluation':ranking_stats(ev['pairs'],eval_scores)},
          'calibration_fixed_threshold_without_guard':metric_row(cal['pairs'],cal_fixed_raw),
          'calibration_fixed_threshold_with_intent_guard':metric_row(cal['pairs'],cal_fixed_guard),
          'evaluation_fixed_threshold_without_guard':metric_row(ev['pairs'],fixed_raw),
          'evaluation_fixed_threshold_with_intent_guard':metric_row(ev['pairs'],fixed_guard),
          'opposite_categories_at_fixed_threshold_with_guard':{k:v for k,v in per_category(ev['pairs'],fixed_guard).items() if k.startswith('opposite_')},
          'calibration_selected_threshold_after_intent_guard':chosen['threshold'],'threshold_selection':chosen['selection'],
          'calibration_metrics_at_selected_threshold':chosen['calibration_metrics'],
          'evaluation_at_calibration_selected_threshold_with_guard':metric_row(ev['pairs'],chosen_eval),
          'evaluation_categories_at_calibration_selected_threshold_with_guard':per_category(ev['pairs'],chosen_eval),
          'timing':{k:v for k,v in result.items() if k not in {'calibration_scores','evaluation_scores'}}}
    ce_cal=cross['calibration_scores']; ce_eval=cross['evaluation_scores']
    ce_cal_fixed_raw=[s>=cross_reference_threshold for s in ce_cal]
    ce_cal_fixed_guard=[ok and s>=cross_reference_threshold for s,ok in zip(ce_cal,cal_guard)]
    ce_fixed_raw=[s>=cross_reference_threshold for s in ce_eval]
    ce_fixed_guard=[ok and s>=cross_reference_threshold for s,ok in zip(ce_eval,eval_guard)]
    ce_selected=select_threshold(cal['pairs'],ce_cal,minimum_precision,cal_guard)
    ce_selected_eval=[ok and ce_selected['threshold'] is not None and s>=ce_selected['threshold'] for s,ok in zip(ce_eval,eval_guard)]
    minilm=models['sentence-transformers/all-MiniLM-L6-v2']; m_cal=minilm['calibration_scores']; m_eval=minilm['evaluation_scores']
    cascade_cal_mask=[ok and sim>=embedding_threshold for ok,sim in zip(cal_guard,m_cal)]
    cascade_eval_mask=[ok and sim>=embedding_threshold for ok,sim in zip(eval_guard,m_eval)]
    cascade_threshold=select_threshold(cal['pairs'],ce_cal,minimum_precision,cascade_cal_mask)
    cascade_cal=[ok and threshold is not None and sim>=embedding_threshold and ce_score>=threshold
                 for ok,sim,ce_score in zip(cal_guard,m_cal,ce_cal) for threshold in [cascade_threshold['threshold']]]
    cascade_eval=[ok and cascade_threshold['threshold'] is not None and sim>=embedding_threshold and ce_score>=cascade_threshold['threshold']
                  for ok,sim,ce_score in zip(eval_guard,m_eval,ce_eval)]
    summary={'generated_at_utc':datetime.now(timezone.utc).isoformat(),
      'calibration_dataset':{'dataset_id':cal['dataset_id'],'pair_count':len(cal['pairs']),'path':'data/semantic_match_calibration.json'},
      'evaluation_dataset':{'dataset_id':ev['dataset_id'],'pair_count':len(ev['pairs']),'path':'data/semantic_match_final_evaluation.json','query_text_overlap_with_calibration':0,
        'source_datasets':ev.get('source_datasets',[]),'source_paths':ev.get('source_paths',[])},
      'decision_policy':{'minimum_calibration_precision':minimum_precision,'embedding_fixed_baseline_threshold':embedding_threshold,
        'cross_encoder_reference_threshold':cross_reference_threshold,
        'selection':'threshold maximizes calibration candidate coverage among nonzero-coverage points meeting minimum precision; no threshold is selected on held-out evaluation data',
        'cache_hit_coverage':'fraction of constructed pair comparisons accepted as candidate cache hits; not a traffic-weighted production hit rate',
        'confidence_intervals':'Wilson score intervals at the pair level; not adjusted for within-topic dependence or annotator uncertainty',
        'intent_guard':'remove candidates with explicit opposing action polarity or a reversed/different parsed from-to route before learned semantic validation'},
      'embedding_models':model_results,
      'cross_encoder':{'model':cross_id,'signal':'STS-relatedness score; not a proof of answer interchangeability','fixed_reference_threshold':cross_reference_threshold,
        'score_separation':{'calibration':ranking_stats(cal['pairs'],ce_cal),'evaluation':ranking_stats(ev['pairs'],ce_eval)},
        'calibration_fixed_threshold_without_guard':metric_row(cal['pairs'],ce_cal_fixed_raw),
        'calibration_fixed_threshold_with_intent_guard':metric_row(cal['pairs'],ce_cal_fixed_guard),
        'evaluation_fixed_threshold_without_guard':metric_row(ev['pairs'],ce_fixed_raw),'evaluation_fixed_threshold_with_intent_guard':metric_row(ev['pairs'],ce_fixed_guard),
        'opposite_categories_at_fixed_threshold_with_guard':{k:v for k,v in per_category(ev['pairs'],ce_fixed_guard).items() if k.startswith('opposite_')},
        'calibration_selected_threshold_after_intent_guard':ce_selected['threshold'],'threshold_selection':ce_selected['selection'],
        'calibration_metrics_at_selected_threshold':ce_selected['calibration_metrics'],
        'evaluation_at_calibration_selected_threshold_with_guard':metric_row(ev['pairs'],ce_selected_eval),
        'evaluation_categories_at_calibration_selected_threshold_with_guard':per_category(ev['pairs'],ce_selected_eval),
        'timing':{k:v for k,v in cross.items() if k not in {'calibration_scores','evaluation_scores'}}},
      'cascade_minilm_plus_cross_encoder_and_guard':{'embedding_candidate_threshold':embedding_threshold,
        'cross_encoder_calibration_threshold':cascade_threshold['threshold'],'threshold_selection':cascade_threshold['selection'],
        'calibration_metrics':metric_row(cal['pairs'],cascade_cal),'evaluation_metrics':metric_row(ev['pairs'],cascade_eval),
        'evaluation_categories':per_category(ev['pairs'],cascade_eval),
        'timing_note':'CrossEncoder runtime scores only the bounded top candidate shortlist after bi-encoder retrieval; measured experiment scored all labeled pairs for fair signal comparison.'},
      'intent_guard_evaluation':{'calibration_conflict_pairs':sum(not x for x in cal_guard),'evaluation_conflict_pairs':sum(not x for x in eval_guard),
        'evaluation_labeled_positive_pairs_blocked':sum(p['label']==1 and not ok for p,ok in zip(ev['pairs'],eval_guard)),
        'evaluation_labeled_negative_pairs_blocked':sum(p['label']==0 and not ok for p,ok in zip(ev['pairs'],eval_guard)),
        'evaluation_opposite_intent_pairs':sum(p['label']==0 and p.get('category','').startswith('opposite_intent') for p in ev['pairs']),
        'evaluation_opposite_intent_pairs_blocked':sum(p['label']==0 and p.get('category','').startswith('opposite_intent') and not ok for p,ok in zip(ev['pairs'],eval_guard)),
        'evaluation_conflict_categories':sorted({p.get('category') for p,ok in zip(ev['pairs'],eval_guard) if not ok}),
        'warning':'High-confidence lexical/routing conflict checks are not a complete contradiction detector and cannot guarantee semantic safety.'},
      'limitations':['Small manually authored data, no independent adjudication, no production sampling; evaluation is held out by query text but labels remain subjective.','Threshold selection can overfit the calibration set; no threshold is established as production-safe.','Bi-encoder cosine and STS CrossEncoder scores measure similarity/relatedness, not guaranteed answer equivalence.','The deterministic conflict guard covers explicit patterns only; it does not detect every contradiction, implication, scope change, entity substitution, or negation construction.','Candidate hit coverage is pair-level coverage on a constructed balanced set, not a traffic-weighted cache-hit rate.','Timing is CPU-only local inference after model download; excludes redis/network/provider latency, concurrency and GPU operation.']}
    raw={'measurement_type':'semantic_cache_pair_model_scores','generated_at_utc':datetime.now(timezone.utc).isoformat(),
      'preprocessing':'whitespace collapse only; preserves case, punctuation, negation and token order; model tokenizer/truncation then applies',
      'evaluation_dataset_sources':ev.get('source_datasets',[]),
      'intent_guard':{'calibration':[detect_intent_conflict(p['query_a'],p['query_b']) for p in cal['pairs']],
        'evaluation':[detect_intent_conflict(p['query_a'],p['query_b']) for p in ev['pairs']]},
      'models':{'embedding':{mid:{'model':mid,'calibration_scores':res['calibration_scores'],'evaluation_scores':res['evaluation_scores']} for mid,res in models.items()},
        'cross_encoder':{'model':cross_id,'calibration_scores':ce_cal,'evaluation_scores':ce_eval}},
      'calibration_pairs':cal['pairs'],'evaluation_pairs':ev['pairs']}
    return summary,raw

def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--calibration',type=Path,default=DEFAULT_CAL); parser.add_argument('--evaluation',type=Path,default=DEFAULT_EVAL)
    parser.add_argument('--additional-evaluation',type=Path,action='append',default=[])
    parser.add_argument('--no-default-additional-evaluation',action='store_true')
    parser.add_argument('--raw-output',type=Path,default=DEFAULT_RAW); parser.add_argument('--summary-output',type=Path,default=DEFAULT_SUMMARY)
    parser.add_argument('--minimum-precision',type=float,default=.90); parser.add_argument('--batch-size',type=int,default=32)
    parser.add_argument('--embedding-threshold',type=float,default=.88); parser.add_argument('--cross-reference-threshold',type=float,default=.80)
    args=parser.parse_args()
    if not 0<args.minimum_precision<=1 or args.batch_size<1: parser.error('minimum precision must be (0,1] and batch-size positive')
    calibration=load_split(args.calibration,'calibration'); base_evaluation=load_split(args.evaluation,'final_evaluation')
    extra_paths=list(args.additional_evaluation)
    if not args.no_default_additional_evaluation and DEFAULT_EXTRA_EVAL.exists():extra_paths.insert(0,DEFAULT_EXTRA_EVAL)
    extras=[load_split(path,'final_evaluation') for path in extra_paths]
    eval_data=dict(base_evaluation[0]); eval_data['pairs']=list(base_evaluation[0]['pairs'])
    eval_data['source_datasets']=[{'dataset_id':base_evaluation[0]['dataset_id'],'path':str(args.evaluation),'pair_count':len(base_evaluation[0]['pairs'])}]
    eval_data['source_paths']=[str(args.evaluation)]
    eval_texts=set(base_evaluation[1])
    for path,(data,texts) in zip(extra_paths,extras):
        eval_data['pairs'].extend(data['pairs']); eval_texts.update(texts)
        eval_data['source_datasets'].append({'dataset_id':data['dataset_id'],'path':str(path),'pair_count':len(data['pairs'])})
        eval_data['source_paths'].append(str(path))
    if extras:eval_data['dataset_id']='combined:'+','.join([base_evaluation[0]['dataset_id'],*(d[0]['dataset_id'] for d in extras)])
    evaluation=(eval_data,eval_texts)
    development=[]
    for path in sorted((ROOT/'data').glob('semantic_match_development*.json')):
        development.append((path,load_split(path,'development')))
    ensure_disjoint_splits([('calibration',calibration[1]),('final_evaluation',evaluation[1]),
                            *[(str(path),data[1]) for path,data in development]])
    summary,raw=run(calibration,evaluation,args.minimum_precision,args.batch_size,args.embedding_threshold,args.cross_reference_threshold)
    for path,payload in ((args.raw_output,raw),(args.summary_output,summary)):
        path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(payload,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    compact={'summary_output':str(args.summary_output),'raw_output':str(args.raw_output),'embedding_models':{},'cross_encoder':{},'cascade':summary['cascade_minilm_plus_cross_encoder_and_guard']}
    for model,result in summary['embedding_models'].items(): compact['embedding_models'][model]={
      'fixed_raw':result['evaluation_fixed_threshold_without_guard'],'fixed_with_guard':result['evaluation_fixed_threshold_with_intent_guard'],
      'calibration_threshold':result['calibration_selected_threshold_after_intent_guard'],'eval_calibrated_with_guard':result['evaluation_at_calibration_selected_threshold_with_guard']}
    compact['cross_encoder']={'fixed_raw':summary['cross_encoder']['evaluation_fixed_threshold_without_guard'],
      'fixed_with_guard':summary['cross_encoder']['evaluation_fixed_threshold_with_intent_guard'],
      'calibration_threshold':summary['cross_encoder']['calibration_selected_threshold_after_intent_guard'],
      'eval_calibrated_with_guard':summary['cross_encoder']['evaluation_at_calibration_selected_threshold_with_guard']}
    print(json.dumps(compact,indent=2))
if __name__=='__main__':main()
