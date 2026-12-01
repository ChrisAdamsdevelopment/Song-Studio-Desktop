"""Bounded NVIDIA text execution. No retries, media upload or automatic selection.
Callers supply authorized context; receipts retain actual response text and usage.
"""
import json,os,time,urllib.request,urllib.error
from song_studio import sha
ENDPOINT="https://integrate.api.nvidia.com/v1/chat/completions"
class ProviderFailure(RuntimeError):
    def __init__(self,code,receipt):
        super().__init__(code);self.receipt=receipt
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
class NvidiaText:
    def __init__(self,key=None,opener=None):
        self.key=key or os.environ.get("NVIDIA_API_KEY","")
        if not self.key:raise ValueError("NVIDIA provider is not configured")
        self.opener=opener or urllib.request.build_opener(NoRedirect())
    def complete(self,model,system,context,*,max_tokens=4096):
        if not isinstance(model,str) or not 1<=len(model)<=200:raise ValueError("explicit model required")
        if type(max_tokens) is not int or not 128<=max_tokens<=8192:raise ValueError("invalid output budget")
        if not isinstance(system,str) or not system.strip():raise ValueError("system instructions required")
        payload={"model":model,"messages":[{"role":"system","content":system},{"role":"user","content":json.dumps(context,ensure_ascii=False,allow_nan=False)}],"max_tokens":max_tokens,"stream":False}
        raw=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode()
        if len(raw)>180000:raise ValueError("context exceeds request budget")
        receipt={"provider":"nvidia","endpoint":ENDPOINT,"requested_model":model,"input_sha256":sha(payload),"max_output_tokens":max_tokens,"attempts":1,"cost_usd":None}
        start=time.monotonic()
        try:
            req=urllib.request.Request(ENDPOINT,data=raw,headers={"Authorization":"Bearer "+self.key,"Content-Type":"application/json"})
            with self.opener.open(req,timeout=50) as response:
                body=response.read(1024*1024+1)
                receipt["http_status"]=response.status
            if len(body)>1024*1024:raise ValueError("response exceeds budget")
            obj=json.loads(body);choice=obj["choices"][0]
            text=choice["message"]["content"]
            receipt.update(response_id=obj.get("id"),actual_model=obj.get("model"),usage=obj.get("usage"),finish_reason=choice.get("finish_reason"),output=text)
            if choice.get("finish_reason")!="stop" or not isinstance(text,str) or not text.strip():raise ValueError("incomplete model output")
            result=json.loads(text)
            if not isinstance(result,dict):raise ValueError("expected JSON object")
            receipt["output_sha256"]=sha(result);receipt["state"]="received"
            return result,receipt
        except urllib.error.HTTPError as e:
            receipt.update(http_status=e.code,state="provider_rejected")
            raise ProviderFailure("provider HTTP "+str(e.code),receipt) from None
        except (ValueError,KeyError,IndexError,TypeError):
            receipt["state"]="invalid_output"
            raise ProviderFailure("provider output did not satisfy the contract",receipt) from None
        except (OSError,TimeoutError):
            receipt["state"]="transport_unknown"
            raise ProviderFailure("provider request outcome unknown; no automatic retry",receipt) from None
        finally:receipt["elapsed_ms"]=round((time.monotonic()-start)*1000)
