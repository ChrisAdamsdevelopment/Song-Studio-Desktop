"use strict";
const button=document.getElementById("customer-login"),statusBox=document.getElementById("customer-status"),storageKey="swe-customer-pkce-v1";
const b64=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
const random=()=>b64(crypto.getRandomValues(new Uint8Array(32)));
let config;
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
 }else button.disabled=false;
}
function failed(){statusBox.textContent="We could not complete sign-in. Please try again.";button.disabled=!config}
button.addEventListener("click",()=>login().catch(failed));
start().catch(failed);
