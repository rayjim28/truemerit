(() => {
'use strict';
const sidebar=document.querySelector('.admin-sidebar'), main=document.querySelector('.admin-main');
if(!sidebar||!main||document.getElementById('tab-wholesale'))return;
const make=(tag,copy='',cls='')=>{
    const el=document.createElement(tag);
    if(copy)el.textContent=copy;
    if(cls)el.className=cls;
    return el;
};
const control=(copy,cls='btn btn-outline')=>{
    const el=make('button',copy,cls);el.type='button';return el;
};
const button=control('Wholesale inquiries','side-nav');
button.dataset.tab='wholesale';
const settings=sidebar.querySelector('[data-tab="settings"]');
if(settings)settings.before(button);
else (document.getElementById('admin-navigation')||sidebar).appendChild(button);
const section=make('section','','admin-tab');
section.id='tab-wholesale';section.hidden=true;
const toolbar=make('div','','admin-section-toolbar');
const heading=make('div');
heading.append(make('h2','Wholesale inquiries'),make('p','Review bulk pricing requests and send owner-approved replies.'));
const refresh=control('Refresh requests');
toolbar.append(heading,refresh);
const notice=make('p','Inquiries are requests, not orders. Confirm pricing and availability before replying. A queued reply is not confirmation of delivery.','tm-wholesale-notice');
const stats=make('div','','tm-wholesale-stats');
const tools=make('div','','tm-wholesale-tools');
const searchLabel=make('label','Search inquiries');
const search=make('input');search.type='search';search.placeholder='Business, email, product or reference';search.autocomplete='off';
searchLabel.append(search);
const filterLabel=make('label','Reply status');
const filter=make('select');
for(const [value,label] of [['all','All inquiries'],['new','Awaiting reply'],['pending','Queued'],['sent','Sent'],['other','Other delivery status']]){
    const option=make('option',label);option.value=value;filter.append(option);
}
filterLabel.append(filter);tools.append(searchLabel,filterLabel);
const meta=make('div','','tm-wholesale-meta');
const count=make('p'), feedback=make('p');
count.setAttribute('aria-live','polite');feedback.setAttribute('role','status');meta.append(count,feedback);
const inbox=make('div','','tm-wholesale-inbox');
const empty=make('p','','tm-wholesale-empty');empty.hidden=true;
section.append(toolbar,notice,stats,tools,meta,inbox,empty,make('p','Showing up to 100 most recent inquiries. Replies are limited to one queued message per inquiry.','tm-wholesale-help'));
main.append(section);
let records=[], busy=false, ready=false;
const reference=item=>'TM-W-'+String(item.id).padStart(6,'0');
const state=item=>!item.reply_status?'new':item.reply_status==='pending'?'pending':item.reply_status==='sent'?'sent':'other';
const stateLabel={new:'Awaiting reply',pending:'Queued',sent:'Sent',other:'Check delivery status'};
function report(copy,kind=''){feedback.textContent=copy;feedback.dataset.state=kind;}
function updateControls(){
    refresh.disabled=busy;
    inbox.setAttribute('aria-busy',String(busy));
    inbox.querySelectorAll('button,textarea').forEach(el=>el.disabled=busy||!ready);
}
function filterCards(){
    if(!ready)return;
    const term=search.value.trim().toLowerCase();
    let shown=0;
    for(const article of inbox.children){
        const item=records.find(x=>String(x.id)===article.dataset.inquiryId);
        if(!item)continue;
        const matches=[item.business_name,item.email,item.product_name,item.id,reference(item)].some(v=>String(v||'').toLowerCase().includes(term));
        article.hidden=!(matches&&(filter.value==='all'||state(item)===filter.value));
        if(!article.hidden)shown++;
    }
    count.textContent=shown+' of '+records.length+' inquiries';
    empty.textContent=records.length?'No inquiries match your filters.':'No wholesale inquiries yet.';
    empty.hidden=shown>0;
}
function updateStats(){
    stats.replaceChildren();
    for(const [label,value] of [['Total loaded',records.length],['Awaiting reply',records.filter(x=>state(x)==='new').length],['Queued',records.filter(x=>state(x)==='pending').length],['Sent',records.filter(x=>state(x)==='sent').length]]){
        const card=make('div','','tm-wholesale-stat');card.append(make('span',label),make('strong',String(value)));stats.append(card);
    }
}
function renderReply(item,article){
    if(item.reply_status){
        const copy=item.reply_status==='sent'?'Reply marked sent by the email sender.':item.reply_status==='pending'?'Reply queued. Delivery depends on the configured email sender.':'Reply recorded with delivery status: '+item.reply_status+'. Check the email queue in Store settings.';
        article.append(make('p',copy,'tm-wholesale-reply-state'));
        return;
    }
    const open=control('Reply to inquiry','tm-wholesale-reply-open');
    open.setAttribute('aria-expanded','false');
    const form=make('form','','tm-wholesale-reply-form');form.hidden=true;
    form.id='wholesale-reply-'+item.id;open.setAttribute('aria-controls',form.id);
    const recipient=make('p','To: '+item.email,'tm-wholesale-reply-help');
    const subject=make('p','Subject: Re: TrueMerit bulk pricing request #'+item.id,'tm-wholesale-reply-subject');
    const label=make('label','Your email reply');
    const message=make('textarea');message.name='message';message.rows=7;message.maxLength=4000;message.minLength=20;message.required=true;
    message.value=['Hello,','','Thank you for contacting TrueMerit Cleaning Supplies about '+item.product_name+' ('+item.quantity+' units).','','We appreciate your interest and are reviewing availability and pricing. We will follow up with the details and next steps.','','Best regards,','TrueMerit Cleaning Supplies'].join('\n');
    const length=make('span','','tm-wholesale-length');
    const updateLength=()=>{length.textContent=message.value.length.toLocaleString('en-US')+' / 4,000 characters';};
    message.addEventListener('input',updateLength);updateLength();label.append(message,length);
    const hint=make('p','Review the draft and enter only confirmed prices or availability. Customers can respond to your configured store contact email.','tm-wholesale-reply-help');
    const actions=make('div','','tm-wholesale-reply-actions');
    const send=control('Queue email reply','tm-wholesale-reply-send');send.type='submit';
    const cancel=control('Cancel','tm-wholesale-reply-cancel');actions.append(send,cancel);
    const status=make('p','','tm-wholesale-reply-feedback');status.setAttribute('role','status');
    form.append(recipient,subject,label,hint,actions,status);article.append(open,form);
    function toggle(expanded){
        if(busy)return;
        form.hidden=!expanded;open.setAttribute('aria-expanded',String(expanded));
        if(expanded)message.focus();else open.focus();
    }
    open.addEventListener('click',()=>toggle(form.hidden));cancel.addEventListener('click',()=>toggle(false));
    form.addEventListener('submit',async event=>{
        event.preventDefault();if(busy||!ready)return;
        const value=message.value.trim();
        if(value.length<20||value.length>4000){status.textContent='Enter a reply between 20 and 4,000 characters.';status.dataset.state='error';return;}
        if(!confirm('Queue this reply to '+item.email+'? Review the pricing and message before confirming.'))return;
        busy=true;updateControls();status.textContent='Queueing reply…';status.dataset.state='';
        try{
            const response=await fetch('/api/admin/wholesale-inquiries/'+encodeURIComponent(item.id)+'/reply',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:value})});
            const data=await response.json().catch(()=>({}));
            if(response.status===401)throw Error('Your admin session expired. Sign in in another tab, then refresh inquiries before retrying.');
            if(response.status===409){ready=false;throw Error('A reply is already queued or sent. Refresh inquiries to check its status.');}
            if(!response.ok||data.ok!==true)throw Error(response.status<500&&typeof data.detail==='string'?data.detail:'Could not confirm the reply. Refresh before retrying if the request was interrupted.');
            item.reply_status=data.status||'pending';
            const replacement=renderCard(item);article.replaceWith(replacement);updateStats();filterCards();
            report('Reply queued for '+reference(item)+'. Delivery is not yet confirmed.','success');
        }catch(err){ready=false;status.textContent=err instanceof TypeError?'Connection interrupted. Refresh inquiries to confirm whether the reply was queued before retrying.':err.message;status.dataset.state='error';}
        finally{busy=false;updateControls();}
    });
}
function renderCard(item){
    const article=make('article','','tm-wholesale-entry');article.dataset.inquiryId=String(item.id);
    const head=make('div','','tm-wholesale-card-head'), info=make('div');
    info.append(make('p',reference(item),'tm-wholesale-reference'),make('h3',item.business_name));
    const badge=make('span',stateLabel[state(item)],'tm-wholesale-badge '+state(item));head.append(info,badge);
    const details=make('dl','','tm-wholesale-details');
    const date=new Date(item.created_at);
    for(const [label,value] of [['Product',item.product_name],['Requested quantity',Number(item.quantity).toLocaleString('en-US')+' units'],['Customer email',item.email],['Submitted',Number.isNaN(date.getTime())?'Unknown':date.toLocaleString()]]){
        const group=make('div');group.append(make('dt',label),make('dd',value));details.append(group);
    }
    article.append(head,details);
    if(item.notes){const notes=make('div','','tm-wholesale-notes');notes.append(make('strong','Customer notes'),make('p',item.notes));article.append(notes);}
    renderReply(item,article);return article;
}
async function load(){
    if(busy)return;
    if(inbox.querySelector('.tm-wholesale-reply-form:not([hidden])')&&!confirm('Refresh inquiries and discard open reply drafts?'))return;
    busy=true;updateControls();report('Loading inquiries…');
    try{
        const response=await fetch('/api/admin/wholesale-inquiries',{credentials:'same-origin'});
        const data=await response.json().catch(()=>null);
        if(response.status===401)throw Error('Your admin session expired. Sign in again in another tab.');
        if(!response.ok||!Array.isArray(data))throw Error('Could not load inquiries.');
        records=data;ready=true;inbox.replaceChildren(...records.map(renderCard));updateStats();filterCards();report('');
    }catch(err){ready=false;report(err.message||'Unable to refresh inquiries. Try again.','error');}
    finally{busy=false;updateControls();}
}
search.addEventListener('input',filterCards);filter.addEventListener('change',filterCards);
button.addEventListener('click',()=>{
    document.querySelectorAll('.admin-tab').forEach(el=>el.hidden=el!==section);
    document.querySelectorAll('.side-nav').forEach(el=>el.classList.toggle('selected',el===button));
    document.getElementById('tab-title').textContent='Wholesale inquiries';
    document.getElementById('tab-subtitle').textContent='Review requests for business pricing.';
    if(!ready)load();
});
refresh.addEventListener('click',load);
})();
