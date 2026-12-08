import logging, json, time
class JsonFormatter(logging.Formatter):
    def format(self, record):
        obj={'timestamp':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(record.created)),'level':record.levelname,'logger':record.name,'message':record.getMessage()}
        if hasattr(record,'request_id'): obj['request_id']=record.request_id
        return json.dumps(obj)
def configure_logging():
    handler=logging.StreamHandler(); handler.setFormatter(JsonFormatter()); root=logging.getLogger(); root.handlers=[handler]; root.setLevel(logging.INFO)
