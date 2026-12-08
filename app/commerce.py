"""InfinitePay integrated checkout; safe by default when secrets are absent.
Uses unique orders. Only payment_check + an atomic server-only RPC grant credits.
"""
import json,os,uuid
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
from datetime import datetime,timedelta,timezone
from fastapi import APIRouter,Header,HTTPException
from pydantic import BaseModel
router=APIRouter()
BASE="https://api.checkout.infinitepay.io"
SUPA=os.getenv("SUPABASE_URL","https://cyijeviwqusrgpoqbugx.supabase.co").rstrip("/")
PUBLIC=os.getenv("PUBLIC_APP_URL","https://rabbit-design-cloud-production.up.railway.app").rstrip("/")
HANDLE=os.getenv("INFINITEPAY_HANDLE","bruno-vieira-wma")

def jsonrequest(url,payload=None,headers=None,method="GET"):
    h={"Accept":"application/json",**(headers or {})}
    if payload is not None:h["Content-Type"]="application/json"
    req=Request(url,headers=h,data=json.dumps(payload).encode() if payload is not None else None,method=method)
    try:
        with urlopen(req,timeout=12) as r:return json.loads(r.read() or b"{}")
    except (HTTPError,URLError,TimeoutError,ValueError) as err:
        raise HTTPException(502,"Falha ao consultar serviço de pagamento/banco") from err

def servicekey():
    key=os.getenv("SUPABASE_SERVICE_ROLE_KEY","").strip()
    if not key:raise HTTPException(503,"Integração privada do Supabase ainda não configurada")
    return {"apikey":key,"Authorization":"Bearer "+key}

def ipkey():
    key=os.getenv("INFINITEPAY_API_KEY","").strip()
    if not key:raise HTTPException(503,"Checkout Integrado ainda não habilitado")
    return {"X-Api-Key":key}

def db(path,params=None,body=None,method="GET"):
    from urllib.parse import urlencode
    url=SUPA+"/rest/v1/"+path+("?"+urlencode(params) if params else "")
    return jsonrequest(url,body,{**servicekey(),"Prefer":"return=representation"},method)

class Plan(BaseModel):plan_code:str

@router.post("/api/checkout/create")
def create_checkout(data:Plan,authorization:str|None=Header(default=None)):
    from app.main import verified_user
    user,_=verified_user(authorization)
    if os.getenv("RABBIT_SALES_ENABLED")!="1" or os.getenv("RABBIT_ASAAS_PUBLIC_CHECKOUT")=="1":
        raise HTTPException(503,"Vendas temporariamente desativadas até a validação do editor online")
    key=ipkey()
    plans=db("plan_catalog",{"select":"code,display_name,price_brl","code":"eq."+data.plan_code,"active":"eq.true"})
    if len(plans)!=1:raise HTTPException(422,"Plano não encontrado")
    plan=plans[0];amount=int(round(float(plan["price_brl"])*100))
    order=str(uuid.uuid4());order_nsu="rabbit-"+order
    rows=db("checkout_orders",body={"id":order,"user_id":user["id"],"plan_code":plan["code"],"order_nsu":order_nsu,"expected_amount_cents":amount,"status":"pending"},method="POST")
    payload={"handle":HANDLE,"items":[{"description":"Rabbit Design — "+plan["display_name"]+" (30 dias)","quantity":1,"price":amount}],
      "order_nsu":order_nsu,
      "redirect_url":PUBLIC+"/dashboard",
      "webhook":{"url":PUBLIC+"/api/checkout/webhook","events":["paid"]},
      "options":{"single_payment":True,"valid_until":(datetime.now(timezone.utc)+timedelta(days=2)).isoformat()}}
    try:
        result=jsonrequest(BASE+"/links",payload,key,method="POST")
        link=result.get("url") or result.get("checkout_url")
        if not isinstance(link,str) or not link.startswith("https://"):
            raise HTTPException(502,"Link de pagamento inválido")
        db("checkout_orders",{"id":"eq."+order},body={"checkout_url":link},method="PATCH")
        return {"order_id":order,"checkout_url":link,"status":"pending"}
    except Exception:
        # Order remains pending and no credits granted. Retried purchase gets a new order.
        raise

def verify_payment(order_nsu,transaction_nsu,slug,user_id=None):
    if not all(isinstance(s,str) and 3<=len(s)<=160 for s in (order_nsu,transaction_nsu,slug)):
        raise HTTPException(422,"Dados da transação incompletos")
    records=db("checkout_orders",{"select":"id,user_id,status,expected_amount_cents,order_nsu","order_nsu":"eq."+order_nsu})
    if len(records)!=1:raise HTTPException(404,"Pedido não encontrado")
    order=records[0]
    if user_id and order["user_id"]!=user_id:raise HTTPException(403,"Esse pedido pertence a outro usuário")
    result=jsonrequest(BASE+"/payment_check",
      {"handle":HANDLE,"order_nsu":order_nsu,"transaction_nsu":transaction_nsu,"slug":slug},
      ipkey(),method="POST")
    if result.get("success") is not True or result.get("paid") is not True:
        return {"status":"pending"}
    if int(result.get("amount") or 0)!=int(order["expected_amount_cents"]):
        raise HTTPException(409,"O valor verificado não corresponde ao plano")
    rpc=jsonrequest(SUPA+"/rest/v1/rpc/activate_verified_checkout",
       {"p_order_id":order["id"],"p_transaction_nsu":transaction_nsu,"p_amount_cents":int(order["expected_amount_cents"])},
       {**servicekey(),"Content-Type":"application/json"},method="POST")
    return {"status":"paid","activation":rpc}

class PaymentProof(BaseModel):
    order_nsu:str
    transaction_nsu:str
    slug:str

@router.post("/api/checkout/verify")
def verify_from_customer(data:PaymentProof,authorization:str|None=Header(default=None)):
    from app.main import verified_user
    user,_=verified_user(authorization)
    return verify_payment(data.order_nsu,data.transaction_nsu,data.slug,user["id"])

@router.post("/api/checkout/webhook")
def webhook(body:dict):
    # InfinitePay's webhook is unsigned. Never trust payload's paid/amount status.
    # Confirm independently using payment_check; then grant through idempotent RPC.
    nsu=body.get("order_nsu");txn=body.get("transaction_nsu");slug=body.get("invoice_slug") or body.get("slug")
    if not isinstance(nsu,str) or not isinstance(txn,str) or not isinstance(slug,str):
        raise HTTPException(400,"Evento sem referências verificáveis")
    result=verify_payment(nsu,txn,slug)
    return {"received":True,"result":result["status"]}
