'use strict';
const el = id => document.getElementById(id);
const esc = x => String(x).replace(/[&<>"']/g, k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
const hex = /^[a-fA-F0-9]{64}$/;
const limit=10;
let sequence=0, activeTip=null, expires;
const priorMarkup=new WeakMap();
function update(element,html) {
    // Leave keyboard focus, selected text and copy feedback intact during polling.
    if(element.childNodes.length && priorMarkup.get(element)===html) return;
    element.innerHTML=html;
    priorMarkup.set(element,html);
}
const arrow = dir => '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+(dir==='back'?'M15 5l-7 7 7 7':'M9 5l7 7-7 7')+'"/></svg>';
const icon = '<svg aria-hidden="true" viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 5v-1q0-1-2-1H5q-2 0-2 2v9q0 2 2 2h1"/></svg>';
const copy = value => '<button class="copy" data-copy="'+esc(value)+'" aria-label="Copy '+esc(value)+'" title="Copy identifier">'+icon+'</button>';
const id = (value,n=9) => '<code title="'+esc(value)+'">'+esc(value.slice(0,n))+'…'+esc(value.slice(-6))+'</code>';
const href = (kind,key) => '#'+kind+'/'+encodeURIComponent(key);
const link = (kind,key,html) => '<a href="'+href(kind,key)+'">'+html+'</a>';
const badge = (text,style='') => '<span class="tag '+style+'">'+esc(text)+'</span>';
const money = atomic => {
    const raw=BigInt(atomic), digits=(raw<0n?-raw:raw).toString().padStart(9,'0');
    return (raw<0n?'−':'')+digits.slice(0,-8)+'.'+digits.slice(-8)+' MEGB';
};
const stamp = time => new Date(time*1000).toISOString().replace('T',' ').slice(0,19);
const dateText = time => new Date(time*1000).toLocaleString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric'});
const timeCell = t => '<td class="compact">'+dateText(t)+' · '+stamp(t).slice(11)+'</td>';
const fail = (status,msg='') => Object.assign(new Error(msg),{status});
const back = '<a href="#blocks" class="back">← Back to blocks</a>';
const codeId = key => '<div class="id"><code>'+esc(key)+'</code>'+copy(key)+'</div>';
const summary = pairs => '<div class="summary">'+pairs.map(([label,val])=>'<div><small>'+label+'</small><strong>'+val+'</strong></div>').join('')+'</div>';
function validateAddress(raw) {
    if(raw!==raw.toLowerCase() && raw!==raw.toUpperCase()) throw fail(400,'Use a single letter case throughout the address.');
    const s=raw.toLowerCase();
    if(!s.startsWith(NETWORK.prefix+':')) throw fail(400,'This explorer accepts only addresses beginning with '+NETWORK.prefix+':.');
    const payload=s.split(':')[1], chars='qpzry9x8gf2tvdw0s3jn54khce6mua7l';
    if(!/^[a-z0-9]+$/.test(s.slice(NETWORK.prefix.length+1)) || ![42,61].includes(payload.length)) throw fail(400);
    // CashAddr checksum and supported script kinds, matching the index's address decoder.
    const data=Array.from(payload,c=>chars.indexOf(c));
    const version=(data[0]<<3)|(data[1]>>2);
    if(data.includes(-1) || !(data.length===42?[0,8,16,24]:[11,27]).includes(version) ||
       (data[data.length-9] & (data.length===42?3:1))) throw fail(400);
    let c=1n;
    const generators=[0x98f2bc8e61n,0x79b76d99e2n,0xf33e5fb3c4n,0xae2eabe2a8n,0x1e4f43e470n];
    for(const n of [...Array.from(NETWORK.prefix,c=>c.charCodeAt(0)&31),0,...data]){
        const top=c>>35n;
        c=((c&0x7ffffffffn)<<5n)^BigInt(n);
        generators.forEach((g,i)=>{if(top & (1n<<BigInt(i))) c^=g;});
    }
    if(c!==1n) throw fail(400,'This address has an invalid checksum. Check the pasted text.');
    return s;
}
async function query(route,offset=0,tip=null) {
    if(ARCHIVE){
        const parts=route.split('/');
        if(parts.length===4 && Object.hasOwn(ARCHIVE.aliases,parts[3]) && parts[2]!=='transactions')
            parts[3]=ARCHIVE.aliases[parts[3]];
        const value=ARCHIVE.pages[parts.join('/')+'@'+offset];
        if(!value) throw fail(404);
        return value;
    }
    const path=route.split('/').map(encodeURIComponent).join('/');
    const resp=await fetch(path+(tip?'?limit=10&offset='+offset+'&tip='+tip.hash:''),{
        cache:'no-store',signal:AbortSignal.timeout(5000)
    });
    if(!resp.ok) throw fail(resp.status);
    return resp.json();
}
function cube(count,active) {
    const p=active?['#ffe59a','#ffbd42','#e89822','#ae600f','#fff0b0','#ffca60']:['#9fceff','#438bea','#2a72d1','#104998','#d9edff','#72b6ff'];
    let faces='';
    const [top,left,right,deep,edge,line]=p;
    const layers=Math.min(5,count);
    for (let i=layers-1;i>=0;i--){
        const y=11*(5-layers+i);
        faces+='<g transform="translate(0 '+y+')">'+
          '<path d="M8 29 50 7 92 29 50 52Z" fill="'+top+'" stroke="'+edge+'" stroke-linejoin="round"/>'+
          '<path d="M8 29 50 52V64L8 41Z" fill="'+left+'" stroke="'+line+'"/>'+
          '<path d="M50 52 92 29V41L50 64Z" fill="'+right+'" stroke="'+line+'"/>'+
          '<path d="M8 40 50 62 92 40v3L50 65 8 43Z" fill="'+deep+'"/>'+
          '<path d="M14 35 34 46M85 36 78 40" stroke="'+edge+'" stroke-width="1.6"/></g>';
    }
    return '<svg viewBox="0 0 100 112" aria-hidden="true">'+faces+'<g transform="translate(0 '+(11*(5-layers))+')">'+
       '<path d="M19 29 50 13 81 29 50 45Z" stroke="'+edge+'" fill="none" stroke-width="1.6"/>'+
       '<path d="M35 29 50 21 65 29 50 37Z" fill="'+deep+'" opacity=".74"/>'+
       '<path d="M41 29 50 24 59 29 50 34Z" fill="'+edge+'"/></g></svg>';
}
function renderChain(blocks,height,selected){
    update(el('chain'),blocks.slice(0,9).reverse().map(b=>
      '<a class="block'+(b.height===selected?' current':'')+'" aria-label="View block '+b.height+'" href="'+href('block',b.height)+'">'+
        cube(b.transactions,b.height===height)+'<b>#'+b.height+'</b><span>'+
        (b.height===height?'Latest block':b.transactions+'<span class="fullword">'+(b.transactions===1?' transaction':' transactions')+'</span><span class="shortword"> tx</span>')+'</span></a>').join(''));
}
function pager(base,page,next,tip) {
    // The hash fragment keeps the index version across reloads and shared links.
    const target = p => '#'+base+'?'+(p>1 && !ARCHIVE?'tip='+tip+'&':'')+'page='+p;
    const prev=page-1;
    const btn=(p,d,rel,live)=>live?'<a href="'+esc(target(p))+'" aria-label="'+rel+' page">'+arrow(d)+'</a>':'<i aria-hidden="true">'+arrow(d)+'</i>';
    return '<nav class="pager" aria-label="Pagination"><span>Page '+page+'</span>'+btn(prev,'back','Previous',prev>0)+btn(page+1,'next','Next',next!=null)+'</nav>';
}
function table(headers,body){
    return '<table><thead><tr>'+headers.map(([title,cls])=>'<th scope="col" class="'+(cls||'')+'">'+title+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody></table>';
}
const tail=p=>'<div class="tail">'+p+'</div>';
const blockLink=h=>link('block',h,'#'+h);
const txLink=tx=>link('tx',tx,id(tx,7));
function home(mode,page,data,tip) {
    const pagination=pager(mode,page,data.next_offset,tip);
    const tabs=['blocks','transactions'].map((m,i)=>'<a href="#'+m+'" '+(mode===m?'aria-current="page"':'')+'>'+['Blocks','Transactions'][i]+'</a>').join('');
    let html='<div class="headline"><nav class="tabs" aria-label="Activity">'+tabs+'</nav>'+pagination+'</div>';
    if(!data.items.length) throw fail(404,'No entries on this page.');
    if(mode==='blocks'){
        html+=table([['Height'],['Block hash','small-hide'],['Time (UTC)','compact'],['Transactions'],['Confirmations']],
          data.items.map(b=>'<tr><td>'+blockLink(b.height)+'</td><td class="small-hide">'+link('block',b.hash,id(b.hash))+copy(b.hash)+'</td>'+
          timeCell(b.time)+'<td>'+b.transactions+'</td><td>'+b.confirmations+'</td></tr>').join(''));
    } else {
        html+=table([['Transaction ID'],['Type'],['Block'],['Time (UTC)','optional'],['Outputs','compact']],
          data.items.map(t=>'<tr><td>'+txLink(t.txid)+'</td><td>'+badge(t.coinbase?'Coinbase':'Transfer',t.coinbase?'blue':'')+'</td><td>'+
          blockLink(t.height)+'</td><td class="optional">'+dateText(t.time)+' · '+stamp(t.time).slice(11)+'</td><td class="cash compact">'+money(t.total_atomic)+'</td></tr>').join(''));
    }
    return html+tail(pagination);
}
function block(b,page,tip) {
    if(!b.items.length) throw fail(404);
    const pagination=pager('block/'+b.hash,page,b.next_offset,tip);
    return '<div class="detail">'+back+'<h2>Block #'+b.height+badge('Canonical')+'</h2>'+codeId(b.hash)+
      summary([['Block time (UTC)',stamp(b.time)],['Confirmations',b.confirmations],['Height',b.height]])+'</div>'+
      table([['Transaction ID'],['Position','compact'],['Type']],b.items.map((tx,i)=>{
         const pos=i+(page-1)*limit;
         return '<tr><td>'+txLink(tx)+copy(tx)+'</td><td class="compact">'+pos+'</td><td>'+(pos?'Transfer':'Coinbase')+'</td></tr>';
      }).join(''))+tail(pagination);
}
function address(data,page,tip) {
    if(page>1 && !data.items.length) throw fail(404);
    return '<div class="detail">'+back+'<h2>Address history</h2>'+codeId(data.address)+
      summary([['Unspent outputs',money(data.balance_atomic)]])+
      '<p class="explain">Includes immature rewards. The indexed total can differ from your spendable wallet balance.</p></div>'+
      table([['Transaction ID'],['Block','small-hide'],['Confirmations','compact'],['Net change']],data.items.map(r=>
        '<tr><td>'+txLink(r.txid)+'</td><td class="small-hide">'+blockLink(r.height)+'</td><td class="compact">'+r.confirmations+
        '</td><td class="cash">'+(BigInt(r.delta_atomic)>0n?'+':'')+money(r.delta_atomic)+'</td></tr>').join(''))+
        tail(pager('address/'+encodeURIComponent(data.address),page,data.next_offset,tip));
}
function io(part,input) {
    return '<div class="io"><h3>'+(input?'Inputs':'Outputs')+'</h3>'+part.items.map(row=>{
        const text=row.address?link('address',row.address,'<code>'+esc(row.address)+'</code>'):row.data?'Data output':'Other locking script';
        const detail=input?'Previous output '+row.vout+' '+txLink(row.prev):'Output '+row.n+
          (row.data?' · Unspendable':row.spent_by?' · Spent by '+txLink(row.spent_by):' · Unspent');
        return '<article><div>'+text+'</div><span class="cash">'+money(row.value_atomic)+'</span><small>'+detail+'</small></article>';
    }).join('')+'</div>';
}
function transaction(t,page,tip) {
    if(page>1 && (t.status!=='confirmed' || (!t.inputs.items.length && !t.outputs.items.length))) throw fail(404);
    let title='<div class="detail">'+back+'<h2>Transaction'+badge(t.status==='confirmed'?'Confirmed':t.status==='orphaned'?'Orphaned':'Unconfirmed',t.status==='confirmed'?'':'warn')+'</h2>'+codeId(t.txid);
    if(t.status!=='confirmed') return title+'<p class="explain">'+(t.status==='orphaned'?'A competing block displaced this transaction. Its outputs are no longer part of the indexed balance.':'This transaction is in the mempool. It has no confirmations yet.')+'</p></div>';
    return title+summary([['Block',blockLink(t.height)],['Confirmations',t.confirmations],['Total output',money(t.total_atomic)],['Fee',t.coinbase?'Coinbase':money(t.fee_atomic)]])+
      (t.coinbase?'<p class="explain">The first transaction in this block records its mining reward. Genesis has no reward.</p>':'')+
      '</div>'+(t.coinbase?'':io(t.inputs,true))+io(t.outputs,false)+tail(pager('tx/'+t.txid,page,t.inputs.next_offset??t.outputs.next_offset,tip));
}
function parseRoute(){
    const raw=location.hash.slice(1)||'blocks';
    const match=/^([a-z]+)(?:\/([^?\/]+))?(?:\?(?:tip=([a-f0-9]{64})&)?page=([1-9]\d{0,4}))?$/.exec(raw);
    if(!match) throw fail(400);
    let [,mode,key='',pin,p='1']=match;
    if((pin && p==='1') || (p!=='1' && ['find','about'].includes(mode))) throw fail(400);
    key=decodeURIComponent(key);
    if(key.length>140) throw fail(400);
    if(['blocks','transactions','about'].includes(mode) && key) throw fail(400);
    if(mode==='address') key=validateAddress(key);
    if(mode==='block' && !hex.test(key) && !/^\d{1,9}$/.test(key)) throw fail(400);
    if(['tx','find'].includes(mode) && !hex.test(key)) throw fail(400);
    if(!['blocks','transactions','about','block','tx','find','address'].includes(mode)) throw fail(400);
    if(mode==='block' && /^\d{1,9}$/.test(key)) key=String(Number(key));
    return [mode,key.toLowerCase(),Number(p),pin];
}
function errors(error,firstPage){
    const msg={
        400:['Check your search','Enter a block height, a full 64-character hash or an address beginning with '+NETWORK.prefix+':.'],
        404:['No match in this history','Check the network and identifier, or browse the most recent blocks.'],
        409:['The chain changed','Return to the first page for the latest results.'],
        429:['Too many requests','Wait a moment before trying again.'],
        503:['Index unavailable','The observation is missing, behind or out of date. Balances are hidden until it catches up.']
    };
    const [title,note]=msg[error.status]||msg[503];
    return '<div class="error"><h2>'+title+'</h2><p class="explain">'+esc(error.status===400&&error.message?error.message:note)+'</p>'+(error.status===409 && firstPage?firstPage:back)+'</div>';
}
function about(){
    const scope=NETWORK.mainnet?'This read-only view shows confirmed MeglaBit mainnet history.':'These records belong to the private MeglaBit test chain. Test funds have no monetary value.';
    return '<div class="detail">'+back+'<h2>About this explorer</h2><p class="explain">'+scope+'</p><h3>Read a block</h3><p class="explain">Height counts from the genesis block at zero. The newest block has one confirmation. Select any block to inspect its transactions.</p><p class="explain">Each layer in the block diagram represents one transaction, up to five layers. Gold marks the latest indexed block.</p><h3>Follow a payment</h3><p class="explain">An input spends a previous output. Select a linked transaction ID to follow it. Amounts show all eight decimal places. Transaction totals include change.</p><h3>Check an address</h3><p class="explain">History groups outputs by locking script. The unspent balance can include immature mining rewards.</p></div>';
}


async function draw(refresh=false){
    const turn=++sequence, content=el('content');
    let healthy=false, recent=null, firstPage=null;
    // A new URL must never show the previous address while waiting for the index.
    // Background polling of the same view should keep focus and selection intact.
    if(!refresh) update(content,'<p class="explain" role="status">Loading history…</p>');
    try {
        const tip=await query('/v1/tip');
        if(turn!==sequence) return;
        if(!tip.ready || tip.network!==NETWORK.prefix || !hex.test(tip.hash) || tip.hash!==tip.indexed_hash) throw fail(503);
        if(activeTip && activeTip!==tip.hash){
            // Never pair a new header with details left on screen from the old chain.
            update(content,'<p class="explain">Updating the indexed history…</p>');
            el('examples').replaceChildren();
            el('chain').replaceChildren();
        }
        if(!ARCHIVE){
            clearTimeout(expires);
            expires=setTimeout(()=>draw(true),Math.max(1000, Math.min(30000,(tip.observed+121)*1000-Date.now())));
        }
        const [blocks,transactions]=await Promise.all([query('/v1/blocks',0,tip),query('/v1/transactions',0,tip)]);
        if(turn!==sequence) return;
        healthy=true;
        recent=blocks.items;
        update(el('sync'),'Indexed through <strong>block #'+esc(tip.indexed_height)+'</strong> · '+esc(NETWORK.label));
        el('when').textContent=(ARCHIVE?'Snapshot':'Observed')+' · '+dateText(tip.observed)+' · '+stamp(tip.observed).slice(11,16)+' UTC';
        el('foot').textContent=ARCHIVE?'Offline copy · '+NETWORK.name:'Read-only view · '+NETWORK.name;
        const sample=transactions.items.find(t=>!t.coinbase);
        const example=sample?await query('/v1/transactions/'+sample.txid,0,tip):null;
        if(turn!==sequence) return;
        const addr=example?.outputs.items.find(o=>o.address)?.address;
        update(el('examples'),'Try '+link('block',tip.height,'Block #'+tip.height)+(sample?link('tx',sample.txid,'A transfer'):'')+(addr?link('address',addr,'An address'):''));
        const [mode,key,page,pin]=parseRoute();
        firstPage='<a class="back" href="'+esc(key?href(mode,key):'#'+mode)+'">Open the first page</a>';
        if(page>1 && !ARCHIVE && pin!==tip.hash) throw fail(409);
        const offset=(page-1)*limit;
        let html='',selected=null;
        if(mode==='find'){
            let target='block';
            try {await query('/v1/blocks/'+key,0,tip);} catch(e){if(e.status===404)target='tx';else throw e;}
            if(turn!==sequence)return;
            location.replace(href(target,key));
            return;
        }
        if(mode==='blocks'||mode==='transactions'){
            const data=offset?await query('/v1/'+mode,offset,tip):mode==='blocks'?blocks:transactions;
            html=home(mode,page,data,tip.hash);
        }else if(mode==='block'){
            const data=await query('/v1/blocks/'+key,offset,tip);
            selected=data.height;
            html=block(data,page,tip.hash);
        }else if(mode==='tx'){
            const data=await query('/v1/transactions/'+key,offset,tip);
            selected=data.height;
            html=transaction(data,page,tip.hash);
        }else if(mode==='address'){
            html=address(await query('/v1/addresses/'+key,offset,tip),page,tip.hash);
        }else html=about();
        if(turn!==sequence)return;
        activeTip=tip.hash;
        renderChain(blocks.items,tip.height,selected);
        update(content,html);
        if(!refresh) el('term').value='';
    }catch(err){
        if(turn!==sequence)return;
        if(!ARCHIVE && (!healthy || err.status===503)){
            clearTimeout(expires);
            expires=setTimeout(()=>draw(true),15000);
        }
        if(!healthy || !err.status || err.status>=500 || err.status===409){
            el('chain').replaceChildren();
            el('examples').replaceChildren();
            update(el('sync'),'Waiting for a current index · '+esc(NETWORK.label));
            el('when').textContent=NETWORK.name;
        }else if(recent?.length){
            renderChain(recent,recent[0].height,null);
        }
        update(content,errors(err instanceof URIError?fail(400):err,firstPage));
    }
    if(!refresh && turn>1 && !document.getElementById('term').matches(':focus')){
        content.focus({preventScroll:true});
        if(scrollY>content.offsetTop-22) content.scrollIntoView({block:'start'});
    }
}
el('search').addEventListener('submit',event=>{
    event.preventDefault();
    const term=el('term').value.trim();
    let route;
    if(hex.test(term)) route=href('find',term);
    else if(/^\d{1,9}$/.test(term)) route=href('block',term);
    else if(/^[A-Za-z0-9]+:[A-Za-z0-9]+$/.test(term))route=href('address',term);
    else route='#invalid';
    if(route===location.hash) draw(); else location.hash=route;
});
document.addEventListener('click',async event=>{
    const button=event.target.closest('button[data-copy]');
    if(!button)return;
    try{
        await navigator.clipboard.writeText(button.dataset.copy);
    }catch{
        const field=document.createElement('textarea');
        field.value=button.dataset.copy;
        document.body.append(field);
        field.select();
        const copied=document.execCommand('copy');
        field.remove();
        button.focus();
        if(!copied){
            button.title='Select and copy the full identifier from its detail page';
            return;
        }
    }
    button.textContent='✓';
    button.classList.add('copied');
    button.setAttribute('aria-label','Copied');
    setTimeout(()=>{
        button.innerHTML=icon;button.classList.remove('copied');button.setAttribute('aria-label','Copy '+button.dataset.copy);
    },1500);
});
const mobile=matchMedia('(max-width:960px)');
function placeholder(){
    el('term').placeholder=mobile.matches?'Height, ID, address':'Height, block hash, transaction ID or address';
}
mobile.addEventListener('change',placeholder);
placeholder();
addEventListener('hashchange',()=>draw());
draw();
