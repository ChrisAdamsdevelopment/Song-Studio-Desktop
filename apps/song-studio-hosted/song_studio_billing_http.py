"""Sandbox billing HTTP routes. Mount only after separate customer auth is configured."""
import json
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.concurrency import run_in_threadpool
from song_studio_stripe_credits import MAX_BODY,PaymentReview

async def limited_body(request,limit):
    raw=bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>limit:raise ValueError("Request too large")
    return bytes(raw)

def billing_routes(service,verifier,secure_headers):
    def response(data,status=200):
        r=secure_headers(JSONResponse(data,status_code=status))
        r.headers["Cache-Control"]="no-store"
        return r
    async def principal(request):
        h=request.headers.get("authorization","")
        if not h.startswith("Bearer "):raise PermissionError("Sign in required")
        return await run_in_threadpool(verifier.verify,h[7:])
    async def input_json(request,keys):
        if request.query_params or request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":raise ValueError()
        obj=json.loads(await limited_body(request,2048))
        if not isinstance(obj,dict) or set(obj)!=set(keys):raise ValueError()
        return obj
    async def balance(request):
        try:
            p=await principal(request)
            if request.query_params:raise ValueError()
            return response(await run_in_threadpool(service.balance,p))
        except PermissionError:return response({"error":"Sign in required."},401)
        except ValueError:return response({"error":"Billing details unavailable."},400)
        except Exception:return response({"error":"Billing temporarily unavailable."},503)
    async def checkout(request):
        try:
            p=await principal(request);obj=await input_json(request,("offer","request_id"))
            return response(await run_in_threadpool(service.start_checkout,p,obj["offer"],obj["request_id"]))
        except PermissionError:return response({"error":"Sign in required."},401)
        except (ValueError,TypeError):return response({"error":"Checkout unavailable. Check your account or retry the same request."},409)
        except Exception:return response({"error":"Checkout temporarily unavailable."},503)
    async def portal(request):
        try:
            p=await principal(request);obj=await input_json(request,("request_id",))
            return response(await run_in_threadpool(service.portal,p,obj["request_id"]))
        except PermissionError:return response({"error":"Sign in required."},401)
        except (ValueError,TypeError):return response({"error":"Billing portal unavailable."},409)
        except Exception:return response({"error":"Billing temporarily unavailable."},503)
    async def webhook(request):
        try:
            raw=await limited_body(request,MAX_BODY)
            signature=request.headers.get("stripe-signature","")
            # Separate signature validation from retryable fulfillment. Invalid
            # signatures never enter the durable inbox.
            from song_studio_stripe_credits import verify_event
            e=verify_event(raw,signature,service.secret,now=int(service.clock()),test_mode=True)
        except (ValueError,TypeError):return response({"error":"Invalid notification."},400)
        try:
            await run_in_threadpool(service._process,e,raw)
            return response({"received":True})
        except Exception:
            # Non-2xx asks Stripe to retry. The signed event is retained for
            # operator retry when initialization, processing and storage permit.
            return response({"error":"Payment notification needs retry."},503)
    return [Route("/api/customer/billing",balance,methods=["GET"]),
            Route("/api/customer/billing/checkout",checkout,methods=["POST"]),
            Route("/api/customer/billing/portal",portal,methods=["POST"]),
            Route("/api/stripe/sandbox-webhook",webhook,methods=["POST"])]
