import base64
import io

import httpx
import pytest
from PIL import Image

from montage.packages.ai_gateway.transport import GatewayError,ImageGateway,request_spec,_public_https,_response_image


def png():
    output=io.BytesIO();Image.new("RGB",(64,64),"#c4a7a1").save(output,format="PNG")
    return output.getvalue()


def test_provider_payloads_keep_all_three_references_and_one_output():
    images=[png()]*3
    cases={"openai":"https://api.openai.com/v1/images/edits",
           "volcengine":"https://ark.cn-beijing.volces.com/api/v3/images/generations",
           "qwen":"https://abc.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/images/generations",
           "tencent":"https://tokenhub.tencentmaas.com/v1/wand/hunyuan-image/v35-generation",
           "xai":"https://api.x.ai/v1/images/edits"}
    for provider,url in cases.items():
        spec=request_spec(provider,"image-model","one garment",images,
                          url if provider=="qwen" else None)
        assert spec["url"]==url
        if provider=="openai":
            assert len(spec["files"])==3 and spec["data"]["n"]=="1"
            assert all(field=="image[]" for field,_ in spec["files"])
        elif provider=="tencent":assert len(spec["json"]["messages"][0]["content"])==4
        elif provider=="xai":assert len(spec["json"]["images"])==3 and spec["json"]["n"]==1
        else:assert len(spec["json"]["image"])==3 and spec["json"]["n"]==1
    with pytest.raises(GatewayError):request_spec("qwen","model","prompt",images+[png()],cases["qwen"])
    assert request_spec("qwen","qwen-image-2.1-pro","prompt",images,cases["qwen"])["json"]["response_format"]=="url"
    current=request_spec("qwen","qwen-image-3.0-pro","prompt",images,cases["qwen"])["json"]
    assert current["response_format"]=="b64_json" and current["prompt_extend"] is False


def test_seedream_refine_accepts_one_original_and_fixed_output_options():
    options={"size":"2912x1456","output_format":"png","background":"opaque",
             "watermark":False}
    spec=request_spec("volcengine","doubao-seedream-5-5-261028",
                      "Edit Image 1 <bbox>200 300 400 500</bbox>",[png()],
                      output_options=options)
    assert len(spec["json"]["image"])==1
    assert all(spec["json"][key]==value for key,value in options.items())
    with pytest.raises(GatewayError):
        request_spec("openai","image-model","prompt",[png()],output_options=options)


def test_gateway_decodes_image_once_and_does_not_retry_rejection_or_timeout():
    calls=[]
    encoded=base64.b64encode(png()).decode()
    def success(request):
        calls.append(request)
        return httpx.Response(200,json={"data":[{"b64_json":encoded}]})
    with httpx.Client(transport=httpx.MockTransport(success)) as client:
        result=ImageGateway(client).generate("xai","image-model","one garment",[png()],"fake-key")
    assert result.startswith(b"\x89PNG") and len(calls)==1
    assert calls[0].headers["authorization"]=="Bearer fake-key"
    count=[]
    def rejected(request):count.append(request);return httpx.Response(401,json={"error":"not authorized"})
    with httpx.Client(transport=httpx.MockTransport(rejected)) as client:
        with pytest.raises(GatewayError) as error:
            ImageGateway(client).generate("xai","image-model","prompt",[png()],"fake-key")
    assert error.value.code=="PROVIDER_REJECTED_401" and not error.value.uncertain
    assert len(count)==1


def test_gateway_preserves_safe_provider_429_code_without_message_or_retry():
    calls=[]
    def limited(request):
        calls.append(request)
        return httpx.Response(429,json={"error":{"code":"SetLimitExceeded",
            "message":"private diagnostic text"}})
    with httpx.Client(transport=httpx.MockTransport(limited)) as client:
        with pytest.raises(GatewayError) as error:
            ImageGateway(client).generate("volcengine","doubao-seedream-5-5-261028",
                                          "prompt",[png()],"fake-key")
    assert len(calls)==1
    assert error.value.code=="PROVIDER_REJECTED_429"
    assert error.value.diagnostic_code=="PROVIDER_REJECTED_429:SetLimitExceeded"
    assert "private" not in error.value.diagnostic_code


def test_gateway_drops_unsafe_provider_error_code():
    def limited(request):
        return httpx.Response(429,json={"error":{"code":"unsafe:secret"}})
    with httpx.Client(transport=httpx.MockTransport(limited)) as client:
        with pytest.raises(GatewayError) as error:
            ImageGateway(client).generate("volcengine","model","prompt",[png()],"fake-key")
    assert error.value.diagnostic_code=="PROVIDER_REJECTED_429"


def test_result_url_rejects_non_allowlisted_and_private_hosts():
    with pytest.raises(GatewayError):_public_https("http://127.0.0.1/x.png",("myqcloud.com",))
    with pytest.raises(GatewayError):_public_https("https://myqcloud.com.evil.example/x.png",("myqcloud.com",))


def test_fixture_response_paths_for_each_supported_wire_protocol():
    generic={"data":[{"b64_json":"encoded"}]}
    for provider in ("openai","volcengine","qwen","xai","openai_multipart","qwen_json"):
        assert _response_image(provider,generic)=="encoded"
    assert _response_image("tencent",{"choices":[{"delta":{"image":{"url":"https://aigc-image.cos.myqcloud.com/x.png"}}}]})


def test_transport_timeout_is_unknown_and_never_retried():
    count=[]
    def timeout(request):
        count.append(request)
        raise httpx.ReadTimeout("timeout",request=request)
    with httpx.Client(transport=httpx.MockTransport(timeout)) as client:
        with pytest.raises(GatewayError) as error:
            ImageGateway(client).generate("xai","image-model","prompt",[png()],"fake-key")
    assert error.value.code=="NETWORK_OUTCOME_UNKNOWN" and error.value.uncertain
    assert len(count)==1
