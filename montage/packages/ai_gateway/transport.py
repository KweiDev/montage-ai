"""Provider-specific image requests behind a single no-retry transport."""
import base64
import binascii
import io
import ipaddress
import re
import socket
from urllib.parse import urlparse

import httpx
from PIL import Image,ImageOps


class GatewayError(ValueError):
    def __init__(self,code,uncertain=False,provider_code=None):
        self.code,self.uncertain,self.provider_code=code,uncertain,provider_code
        super().__init__(code)

    @property
    def diagnostic_code(self):
        return self.code+(":"+self.provider_code if self.provider_code else "")


ENDPOINTS={
    "openai":"https://api.openai.com/v1/images/edits",
    "volcengine":"https://ark.cn-beijing.volces.com/api/v3/images/generations",
    "tencent":"https://tokenhub.tencentmaas.com/v1/wand/hunyuan-image/v35-generation",
    "xai":"https://api.x.ai/v1/images/edits",
}
OUTPUT_HOSTS={
    "openai":("openai.com","oaistatic.com"),
    "qwen":("aliyuncs.com",),
    "volcengine":("volces.com","volccdn.com"),
    "tencent":("myqcloud.com",),
    "xai":("x.ai",),
}


def data_uri(content):
    return "data:image/png;base64,"+base64.b64encode(content).decode("ascii")


def request_spec(provider,model,prompt,images,base_url=None,output_options=None):
    if not images or len(images)>5:raise GatewayError("REFERENCE_COUNT_UNSUPPORTED")
    if output_options and (provider!="volcengine" or not model.startswith("doubao-seedream-5-5-")):
        raise GatewayError("OUTPUT_OPTIONS_UNSUPPORTED")
    url=base_url or ENDPOINTS.get(provider)
    if provider=="qwen" and not base_url:raise GatewayError("QWEN_WORKSPACE_URL_REQUIRED")
    if provider in ("openai_multipart","qwen_json", "qwen"):
        if not url or urlparse(url).scheme!="https" or urlparse(url).username:
            raise GatewayError("INVALID_PROVIDER_URL")
    if not url:raise GatewayError("PROVIDER_PROTOCOL_UNAVAILABLE")
    if provider in ("openai","openai_multipart"):
        return {"url":url,"data":{"model":model,"prompt":prompt,"n":"1"},
                "files":[("image[]",(f"reference-{i}.png",content,"image/png"))
                         for i,content in enumerate(images)],"json":None}
    uris=[data_uri(content) for content in images]
    if provider in ("volcengine","qwen","qwen_json"):
        if provider in ("qwen","qwen_json") and len(images)>3:
            raise GatewayError("REFERENCE_COUNT_UNSUPPORTED")
        response_format=("b64_json" if provider=="qwen_json" or
                         (provider=="qwen" and model.startswith("qwen-image-3.0"))
                         else "url")
        body={"model":model,"prompt":prompt,"image":uris,"n":1,
              "response_format":response_format}
        if output_options:
            if (set(output_options)!={"size","output_format","background","watermark"} or
                    output_options["output_format"]!="png" or
                    output_options["background"]!="opaque" or
                    output_options["watermark"] is not False or
                    not re.fullmatch(r"(?:2K|[1-9][0-9]{2,3}x[1-9][0-9]{2,3})",
                                     output_options["size"])):
                raise GatewayError("INVALID_OUTPUT_OPTIONS")
            body.update(output_options)
        if provider=="qwen":body["prompt_extend"]=False
        return {"url":url,"json":body,"files":None,"data":None}
    if provider=="xai":
        return {"url":url,"json":{"model":model,"prompt":prompt,"images":
                [{"type":"image_url","url":uri} for uri in uris],"response_format":"b64_json","n":1},
                "files":None,"data":None}
    if provider=="tencent":
        return {"url":url,"json":{"model":model,"messages":[{"role":"user","content":
                [{"type":"text","text":prompt}]+[{"type":"image_url","image_url":{"url":uri}}
                for uri in uris]}]},"files":None,"data":None}
    raise GatewayError("PROVIDER_PROTOCOL_UNAVAILABLE")


def _public_https(url,allowed):
    parsed=urlparse(url)
    host=(parsed.hostname or "").lower()
    if (parsed.scheme!="https" or parsed.username or parsed.password or parsed.port or
            not any(host==suffix or host.endswith("."+suffix) for suffix in allowed)):
        raise GatewayError("RESULT_URL_REJECTED",True)
    try:addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    except OSError as exc:raise GatewayError("RESULT_DNS_FAILED",True) from exc
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise GatewayError("RESULT_ADDRESS_REJECTED",True)
    return url


def _response_image(provider,payload):
    if provider=="tencent":
        try:
            delta=payload["choices"][0]["delta"]
            image=delta["image"]
            return image.get("url") or image.get("b64_json")
        except (KeyError,IndexError,TypeError,AttributeError):pass
    try:
        first=payload["data"][0]
        return first.get("b64_json") or first.get("url")
    except (KeyError,IndexError,TypeError,AttributeError):pass
    raise GatewayError("IMAGE_RESPONSE_MISSING",True)


def _provider_error_code(response):
    """Keep a safe provider error code, never its message or request payload."""
    if len(response.content)>16_384:return None
    try:payload=response.json()
    except (ValueError,TypeError):return None
    if not isinstance(payload,dict):return None
    error=payload.get("error")
    code=error.get("code") if isinstance(error,dict) else payload.get("code")
    return code if isinstance(code,str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",code) else None


def _normalise(content):
    if len(content)>20*1024*1024:raise GatewayError("RESULT_TOO_LARGE",True)
    try:
        with Image.open(io.BytesIO(content)) as original:
            if original.width*original.height>40_000_000:raise GatewayError("RESULT_TOO_LARGE",True)
            image=ImageOps.exif_transpose(original).convert("RGB")
        output=io.BytesIO();image.save(output,format="PNG")
        return output.getvalue()
    except (OSError,ValueError) as exc:
        if isinstance(exc,GatewayError):raise
        raise GatewayError("INVALID_RESULT_IMAGE",True) from exc


class ImageGateway:
    def __init__(self,client=None):
        self.client=client

    def generate(self,provider,model,prompt,images,key,base_url=None,output_options=None):
        spec=request_spec(provider,model,prompt,images,base_url,output_options)
        own=self.client is None
        client=self.client or httpx.Client(timeout=httpx.Timeout(connect=15,read=300,write=120,pool=15),
                                           follow_redirects=False,trust_env=False)
        try:
            try:response=client.post(spec["url"],headers={"Authorization":"Bearer "+key},
                json=spec["json"],data=spec["data"],files=spec["files"])
            except httpx.RequestError as exc:raise GatewayError("NETWORK_OUTCOME_UNKNOWN",True) from exc
            if response.status_code in (400,401,403,422,429):
                raise GatewayError("PROVIDER_REJECTED_"+str(response.status_code),
                                   provider_code=_provider_error_code(response))
            if response.status_code>=300:raise GatewayError("PROVIDER_OUTCOME_UNKNOWN",True)
            if len(response.content)>30*1024*1024:raise GatewayError("RESULT_TOO_LARGE",True)
            try:result=_response_image(provider,response.json())
            except (ValueError,TypeError) as exc:raise GatewayError("IMAGE_RESPONSE_INVALID",True) from exc
            if isinstance(result,str) and result.startswith("https://"):
                allowed=OUTPUT_HOSTS.get(provider,())
                _public_https(result,allowed)
                try:
                    with client.stream("GET",result,follow_redirects=False) as remote:
                        if remote.status_code!=200:raise GatewayError("RESULT_DOWNLOAD_FAILED",True)
                        content=bytearray()
                        for chunk in remote.iter_bytes():
                            content.extend(chunk)
                            if len(content)>20*1024*1024:raise GatewayError("RESULT_TOO_LARGE",True)
                    return _normalise(bytes(content))
                except httpx.RequestError as exc:raise GatewayError("RESULT_DOWNLOAD_FAILED",True) from exc
            try:
                encoded=result.split(",",1)[1] if result.startswith("data:") else result
                if len(encoded)>28*1024*1024:raise GatewayError("RESULT_TOO_LARGE",True)
                content=base64.b64decode(encoded,validate=True)
            except (ValueError,binascii.Error,AttributeError) as exc:
                if isinstance(exc,GatewayError):raise
                raise GatewayError("INVALID_RESULT_IMAGE",True) from exc
            return _normalise(content)
        finally:
            if own:client.close()
