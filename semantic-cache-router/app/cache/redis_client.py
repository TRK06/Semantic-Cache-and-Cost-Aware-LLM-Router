import json, struct
from app.config import get_settings

class RedisVectorStore:
    """Redis Stack KNN storage plus Redis-shared counters and tenant entry counts."""
    def __init__(self,index='semantic_cache_idx_v2',prefix='semcache:'):
        self.client=None; self.ready=False; self.index=index; self.prefix=prefix

    @staticmethod
    def _text(value): return value.decode() if isinstance(value,bytes) else value

    @classmethod
    def _mapping(cls,value):
        if isinstance(value,dict): return {cls._text(k):v for k,v in value.items()}
        if isinstance(value,(list,tuple)) and len(value)%2==0:
            return {cls._text(value[i]):value[i+1] for i in range(0,len(value),2)}
        return {}

    @classmethod
    def _walk(cls,node):
        yield node
        if isinstance(node,dict):
            for item in node.values(): yield from cls._walk(item)
        elif isinstance(node,(list,tuple)):
            for item in node: yield from cls._walk(item)

    @classmethod
    def _index_schema(cls,info):
        for node in cls._walk(info):
            mapping=cls._mapping(node)
            if mapping.get('attributes'):
                attrs=mapping['attributes']
                parsed=[cls._mapping(item) for item in attrs]
                return parsed
        return []

    @classmethod
    def _vector_dimension(cls,attrs):
        for attr in attrs:
            if cls._text(attr.get('identifier',''))!='embedding': continue
            def find_dim(node):
                mapping=cls._mapping(node)
                for key,value in mapping.items():
                    if cls._text(key).lower() in {'dim','dimensions'}:
                        try: return int(cls._text(value))
                        except (TypeError,ValueError): pass
                if isinstance(node,dict): children=node.values()
                elif isinstance(node,(list,tuple)): children=node
                else: children=[]
                for child in children:
                    found=find_dim(child)
                    if found is not None: return found
                return None
            return find_dim(attr)
        return None

    async def connect(self,expected_dimensions:int|None=None):
        import redis.asyncio as redis
        cfg=get_settings(); expected_dimensions=expected_dimensions or cfg.embedding_dimensions
        self.client=redis.from_url(cfg.redis_url,decode_responses=False,socket_connect_timeout=1,socket_timeout=2)
        await self.client.ping()
        try:
            info=await self.client.execute_command('FT.INFO',self.index)
            attrs=self._index_schema(info)
            actual=self._vector_dimension(attrs)
            if actual is None: raise RuntimeError('Existing Redis vector index has no readable embedding dimension; recreate semantic_cache_idx_v2')
            if actual!=expected_dimensions: raise RuntimeError(f'Redis vector index dimension {actual} differs from active embedding dimension {expected_dimensions}; recreate {self.index}')
            names={self._text(a.get('identifier','')) for a in attrs}
            required={'tenant','version','metadata','provider','generation_config_hash','quality_rank','model_tier_rank','embedding'}
            if not required.issubset(names): raise RuntimeError(f'Redis index schema is missing required fields: {sorted(required-names)}')
        except Exception as exc:
            if 'unknown index name' not in str(exc).lower(): raise
            await self.client.execute_command('FT.CREATE',self.index,'ON','HASH','PREFIX','1',self.prefix,'SCHEMA',
              'tenant','TAG','version','TAG','metadata','TEXT','provider','TAG','generation_config_hash','TAG',
              'quality_rank','NUMERIC','model_tier_rank','NUMERIC','model_tier','TAG','quality','TAG',
              'embedding','VECTOR','HNSW','6','TYPE','FLOAT32','DIM',str(expected_dimensions),'DISTANCE_METRIC','COSINE')
        self.ready=True

    async def close(self):
        if self.client: await self.client.aclose()

    async def put(self,item:dict,ttl:int):
        key=self.prefix+item['id']; vec=struct.pack(f'{len(item["embedding"])}f',*item['embedding'])
        payload={k:(json.dumps(v,separators=(',',':'),sort_keys=True) if isinstance(v,(dict,list)) else str(v)) for k,v in item.items() if k!='embedding'}
        if item.get('embedding'): payload['embedding']=vec
        pipe=self.client.pipeline(transaction=True)
        pipe.hset(key,mapping=payload); pipe.expire(key,ttl)
        exact_key=item.get('exact_key')
        if exact_key:
            exact_index=self.prefix+'exact:'+str(exact_key)
            pipe.sadd(exact_index,item['id']); pipe.expire(exact_index,ttl)
        await pipe.execute()

    async def get_exact(self,exact_key:str)->list[dict]:
        members=await self.client.smembers(self.prefix+'exact:'+exact_key)
        rows=[]
        for member in members:
            cache_id=self._text(member)
            obj=await self.get(cache_id)
            if obj and obj.get('exact_key')==exact_key: rows.append(obj)
            elif obj is None: await self.client.srem(self.prefix+'exact:'+exact_key,member)
        return rows

    async def get(self,cache_id:str)->dict|None:
        raw=await self.client.hgetall(self.prefix+cache_id)
        if not raw:return None
        obj={self._text(k):self._text(v) for k,v in raw.items() if self._text(k)!='embedding'}
        for key in ('metadata','generation_config'):
            try: obj[key]=json.loads(obj.get(key,'{}'))
            except Exception: obj[key]={}
        obj['id']=cache_id
        return obj

    @staticmethod
    def _escape_tag(value:str)->str:
        return ''.join('\\'+ch if ch in r',.<>{}[]"\':;!@#$%^&*()-+=~|/\\ ' else ch for ch in str(value))

    async def search(self,vector:list[float],tenant:str,version:str,quality:str,provider:str,generation_config_hash:str,
                     min_tier_rank:int,limit:int=10)->list[dict]:
        query=(f'(@tenant:{{{self._escape_tag(tenant)}}} @version:{{{self._escape_tag(version)}}} '
               f'@provider:{{{self._escape_tag(provider)}}} @generation_config_hash:{{{generation_config_hash}}} '
               f'@quality_rank:[{int({"economy":1,"balanced":2,"high":3}.get(quality,2))} +inf] '
               f'@model_tier_rank:[{int(min_tier_rank)} +inf])=>[KNN $K @embedding $B AS distance]')
        blob=struct.pack(f'{len(vector)}f',*vector)
        fields=['id','tenant','version','query','response','model','metadata','timestamp','ttl','distance','model_tier','model_tier_rank','quality','quality_rank','provider','generation_config','generation_config_hash']
        raw=await self.client.execute_command('FT.SEARCH',self.index,query,'PARAMS','4','K',str(limit),'B',blob,'SORTBY','distance','RETURN',str(len(fields)),*fields,'DIALECT','2')
        rows=[]
        for i in range(1,len(raw),2):
            fields_raw=raw[i+1]; obj={self._text(fields_raw[j]):fields_raw[j+1] for j in range(0,len(fields_raw),2)}
            decoded={k:self._text(v) for k,v in obj.items()}
            try:
                decoded['metadata']=json.loads(decoded.get('metadata','{}')); decoded['generation_config']=json.loads(decoded.get('generation_config','{}'))
                decoded['id']=decoded.get('id',self._text(raw[i]).replace(self.prefix,'')); decoded['_distance']=float(decoded.get('distance',1))
                decoded['quality_rank']=int(decoded.get('quality_rank',0)); decoded['model_tier_rank']=int(decoded.get('model_tier_rank',0)); decoded['ttl']=int(decoded.get('ttl',0))
            except Exception: continue
            rows.append(decoded)
        return rows

    async def list_entries(self,tenant:str,offset:int=0,limit:int=100)->list[dict]:
        fields=['id','tenant','version','query','response','model','metadata','timestamp','ttl','model_tier','quality','provider']
        raw=await self.client.execute_command('FT.SEARCH',self.index,
            f'@tenant:{{{self._escape_tag(tenant)}}}','LIMIT',str(offset),str(limit),
            'RETURN',str(len(fields)),*fields,'DIALECT','2')
        rows=[]
        for i in range(1,len(raw),2):
            fields_raw=raw[i+1]
            obj={self._text(fields_raw[j]):self._text(fields_raw[j+1]) for j in range(0,len(fields_raw),2)}
            try:
                obj['metadata']=json.loads(obj.get('metadata','{}'))
                obj['id']=obj.get('id',self._text(raw[i]).replace(self.prefix,''))
                obj['ttl']=int(obj.get('ttl',0))
            except Exception:
                continue
            rows.append(obj)
        return rows

    async def record_event(self,tenant:str,event:str):
        key=self.prefix+'stats:'+tenant
        pipe=self.client.pipeline(transaction=True)
        if event=='miss': pipe.hincrby(key,'misses',1)
        elif event in {'exact','semantic'}:
            pipe.hincrby(key,'hits',1)
            pipe.hincrby(key,'exact_hits' if event=='exact' else 'semantic_hits',1)
        else:
            field='validator_errors' if event=='validator_errors' else event
            pipe.hincrby(key,field,1)
        await pipe.execute()

    async def stats(self,tenant:str)->dict:
        key=self.prefix+'stats:'+tenant; raw=await self.client.hgetall(key)
        counters={self._text(k):int(self._text(v)) for k,v in raw.items()}
        values={name:counters.get(name,0) for name in ('hits','misses','exact_hits','semantic_hits',
            'intent_rejected','validator_rejected','validator_errors','semantic_disabled')}
        result=await self.client.execute_command('FT.SEARCH',self.index,f'@tenant:{{{self._escape_tag(tenant)}}}','LIMIT','0','0')
        entries=int(result[0]) if result else 0; total=values['hits']+values['misses']
        return {**values,'entries':entries,'hit_rate':values['hits']/total if total else 0.0}

    async def delete(self,cache_id:str):
        obj=await self.get(cache_id)
        result=await self.client.delete(self.prefix+cache_id)
        if obj and obj.get('exact_key'):
            await self.client.srem(self.prefix+'exact:'+obj['exact_key'],cache_id)
        return result
