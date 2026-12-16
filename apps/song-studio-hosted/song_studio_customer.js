"use strict";
const button=document.getElementById("customer-login"),statusBox=document.getElementById("customer-status"),storageKey="swe-customer-pkce-v1";
const b64=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
const random=()=>b64(crypto.getRandomValues(new Uint8Array(32)));
let config,accessToken;
async function login(){
 button.disabled=true;
 const state=random(),verifier=random(),challenge=b64(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(verifier)));
 sessionStorage.setItem(storageKey,JSON.stringify({state,verifier}));
 const params=new URLSearchParams({client_id:config.client_id,response_type:"code",redirect_uri:location.origin+"/customer",scope:config.scope,audience:config.audience,connection:"google-oauth2",state,code_challenge:challenge,code_challenge_method:"S256"});
 location.assign(config.issuer+"authorize?"+params);
}
async function start(){
 const response=await fetch("/api/customer/config",{cache:"no-store"});
 if(!response.ok)throw Error();
 config=await response.json();
 const q=new URLSearchParams(location.search);
 if(q.has("code")||q.has("error")){
  const saved=sessionStorage.getItem(storageKey);sessionStorage.removeItem(storageKey);
  history.replaceState(null,"","/customer");
  if(!saved||q.has("error")||q.getAll("code").length!==1||q.getAll("state").length!==1)throw Error();
  const pkce=JSON.parse(saved);
  if(pkce.state!==q.get("state"))throw Error();
  const tokenResponse=await fetch(config.issuer+"oauth/token",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({grant_type:"authorization_code",client_id:config.client_id,code:q.get("code"),redirect_uri:location.origin+"/customer",code_verifier:pkce.verifier})});
  if(!tokenResponse.ok)throw Error();
  const t=await tokenResponse.json();
  if(typeof t.access_token!=="string")throw Error();
  const registered=await fetch("/api/customer/register",{method:"POST",headers:{Authorization:"Bearer "+t.access_token},cache:"no-store"});
  if(!registered.ok)throw Error();
  const account=await registered.json();
  if(account.session!=="authenticated")throw Error();
  statusBox.textContent=account.created?"Your account has been created.":"Welcome back. Your account is ready.";
  button.hidden=true;
  accessToken=t.access_token;
  if(account.billing_enabled===true){document.getElementById("customer-billing").hidden=false;await loadBilling()}
 }else button.disabled=false;
}
function failed(){statusBox.textContent="We could not complete sign-in. Please try again.";button.disabled=!config}
button.addEventListener("click",()=>login().catch(failed));
start().catch(failed);

const billMessage=document.getElementById("billing-message");
let billBusy=false;
function node(tag,text,cls){const e=document.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e}
async function billRequest(path,body){
 const headers={Authorization:"Bearer "+accessToken};if(body)headers["Content-Type"]="application/json";
 const r=await fetch("/api/customer/billing"+path,{method:body?"POST":"GET",headers,body:body?JSON.stringify(body):undefined,cache:"no-store"});
 if(!r.ok)throw Error();return r.json();
}
function usd(cents){return (cents/100).toLocaleString("en-US",{style:"currency",currency:"USD"})}
function newRequest(){return crypto.randomUUID().replace(/-/g,"")}
function hosted(url,host){const u=new URL(url);if(u.protocol!=="https:"||u.host!==host||u.username||u.password)throw Error();location.assign(u.href)}
async function beginCheckout(offer){
 if(billBusy)return;billBusy=true;billMessage.textContent="Opening secure test checkout...";
 const key="swe-billing-request:"+offer.code;let id=sessionStorage.getItem(key);
 if(!id){id=newRequest();sessionStorage.setItem(key,id)}
 try{
  const r=await billRequest("/checkout",{offer:offer.code,request_id:id});
  if(r.state==="open"){hosted(r.url,"checkout.stripe.com");return}
  if(r.state==="complete"||r.state==="expired")sessionStorage.removeItem(key);
  billMessage.textContent=r.state==="processing"?"Payment is being verified. Refresh your balance shortly.":"Checkout updated. You can start a new checkout when ready.";
  await loadBilling();
 }catch(e){billMessage.textContent="Checkout could not be opened. Try again or manage your existing billing."}
 finally{billBusy=false}
}
async function loadBilling(){
 try{
  const b=await billRequest("");if(b.sandbox!==true)throw Error();
  document.getElementById("credit-available").textContent=b.credits.available.toLocaleString("en-US");
  const k=b.credits.by_kind;document.getElementById("credit-detail").textContent=`${k.trial} trial \u00b7 ${k.monthly} monthly \u00b7 ${k.purchased} purchased \u00b7 ${b.credits.reserved} reserved`;
  const labels={none:"No membership",trialing:"Free trial",active:"Active",canceled:"Canceled",past_due:"Payment needs attention",unpaid:"Payment needs attention",incomplete:"Awaiting payment",incomplete_expired:"Expired",paused:"Paused"};
  document.getElementById("membership-state").textContent=labels[b.subscription]||"Check billing";
  document.getElementById("billing-portal").hidden=!b.has_customer;
  const list=document.getElementById("credit-offers");list.replaceChildren();
  if(b.review_required){list.append(node("p","Your account needs a payment review before new purchases or creative requests.","hint"));return}
  for(const o of b.offers){
   if(o.kind==="monthly"&&!['none','canceled','incomplete_expired'].includes(b.subscription))continue;
   const card=node("article",null,"breakdown-card"),monthly=o.kind==="monthly";
   card.append(node("h3",monthly?"Monthly membership":`${o.credits} creative credits`),node("p",monthly?`${usd(o.price_cents)} / month ? ${o.credits} credits per month`:`${usd(o.price_cents)} one-time purchase`));
   if(monthly&&o.trial_days)card.append(node("p",`${o.trial_days}-day free trial${o.trial_credits?` with ${o.trial_credits} credits`:''}. Then ${usd(o.price_cents)} per month.`,"hint"));
   if(!monthly)card.append(node("p","Purchased credits do not expire.","hint"));
   const btn=node("button",monthly?"Start test membership":"Buy test credits","primary");btn.type="button";btn.addEventListener("click",()=>beginCheckout(o));card.append(btn);list.append(card);
  }
 }catch(e){billMessage.textContent="Your billing details could not be loaded. Try refreshing."}
}
document.getElementById("billing-refresh").addEventListener("click",()=>loadBilling());
document.getElementById("billing-portal").addEventListener("click",async()=>{
 if(billBusy)return;billBusy=true;
 try{const r=await billRequest("/portal",{request_id:newRequest()});hosted(r.url,"billing.stripe.com")}
 catch(e){billMessage.textContent="Billing portal could not be opened. Try again."}
 finally{billBusy=false}
});
