// Route API traffic from published Node servers to one loopback-only test backend.
const http=require('node:http'),https=require('node:https'),net=require('node:net');
const base=new URL(process.env.FIXTURE_URL);
if(base.hostname!=='127.0.0.1') throw Error("Only loopback fixtures");
const orig=net.Socket.prototype.connect;
net.Socket.prototype.connect=function(...args){
 const o=Array.isArray(args[0])?args[0][0]:args[0];
 if(!o||o.host!=='127.0.0.1'||+o.port!==+base.port) throw Error('Only local fixture allowed');
 return orig.apply(this,args);
};
const oldFetch=globalThis.fetch;
globalThis.fetch=(input,init)=>{
 const r=new Request(input,init),u=new URL(r.url);
 return oldFetch(base.origin+u.pathname+u.search,{method:r.method,headers:r.headers,body:r.body,duplex:'half',signal:r.signal,redirect:'error'});
};
const send=http.request;
function local(arg,opts,cb){
 if(typeof opts==='function'){cb=opts;opts={}}
 const u=typeof arg==='string'?new URL(arg):arg;
 const options={...(u instanceof URL?{path:u.pathname+u.search}:u),...opts};
 for(const k of ['agent','createConnection','socketPath','_defaultAgent','host','auth','lookup'])delete options[k];
 const req=send({...options,hostname:'127.0.0.1',port:base.port,protocol:'http:'},cb);
 // Stripe's NodeHttpClient waits for the TLS socket event before sending data.
 // Its loopback transport is HTTP, so signal readiness on TCP connect here.
 if(process.env.STRIPE_SECRET_KEY) req.once('socket',s=>s.once('connect',()=>s.emit('secureConnect')));
 return req;
}
http.request=https.request=local;
http.get=https.get=(...args)=>{const req=local(...args);req.end();return req};
require('node:module').syncBuiltinESMExports();
