const {createApp} = Vue;
createApp({
  data: () => ({actor:'east-demo-token',courses:[],course:'',items:[],total:0,page:1,search:'',sort:'issue_date',direction:'desc',loading:false,issuing:false,exporting:false,revoking:false,error:'',operation:null,detail:null,retryKey:null,retryCourse:null,generation:0,listRequest:0}),
  mounted(){this.refresh()},
  methods:{
    async api(url, options={}, actor=this.actor){
      const r = await fetch(url,{...options,headers:{'X-Actor-Token':actor,'Content-Type':'application/json',...options.headers}});
      if(!r.ok){let data;try{data=await r.json()}catch{data={error:r.statusText}}throw new Error(data.error||`HTTP ${r.status}`)}
      return r.json();
    },
    params(){return new URLSearchParams({search:this.search,sort:this.sort,direction:this.direction})},
    async refresh(){
      const gen=this.generation;
      try{const courses=await this.api('/api/courses');if(gen!==this.generation)return;this.courses=courses;if(!courses.some(c=>c.id===this.course))this.course=courses[0]?.id||'';await this.load()}catch(e){if(gen===this.generation)this.error=e.message}
    },
    switchActor(){this.generation++;this.listRequest++;Object.assign(this,{page:1,items:[],total:0,courses:[],course:'',detail:null,operation:null,retryKey:null,retryCourse:null,error:'',issuing:false,revoking:false,exporting:false});this.refresh()},
    async load(){const gen=this.generation,id=++this.listRequest;this.loading=true;this.error='';try{const data=await this.api(`/api/certificates?${this.params()}&page=${this.page}`);if(gen!==this.generation||id!==this.listRequest)return;this.items=data.items;this.total=data.total}catch(e){if(gen===this.generation&&id===this.listRequest){this.error=e.message;this.items=[]}}finally{if(gen===this.generation&&id===this.listRequest)this.loading=false}},
    async issue(){if(this.issuing)return;const gen=this.generation;this.issuing=true;this.error='';if(!this.retryKey||this.retryCourse!==this.course){this.retryKey=crypto.randomUUID();this.retryCourse=this.course}try{const data=await this.api('/api/bulk-issue',{method:'POST',headers:{'Idempotency-Key':this.retryKey},body:JSON.stringify({course_id:this.course})});if(gen!==this.generation)return;this.operation=data;this.retryKey=null;this.page=1;await this.load()}catch(e){if(gen===this.generation)this.error=e.message+' Retry uses the same operation key.'}finally{if(gen===this.generation)this.issuing=false}},
    async openDetail(id){const gen=this.generation;try{const data=await this.api(`/api/certificates/${id}`);if(gen===this.generation)this.detail=data}catch(e){if(gen===this.generation)this.error=e.message}},
    async revoke(){if(this.revoking||!confirm('Revoke this certificate? This cannot be undone in this demo.'))return;const gen=this.generation,id=this.detail.id;this.revoking=true;try{await this.api(`/api/certificates/${id}/revoke`,{method:'POST'});if(gen!==this.generation)return;await this.openDetail(id);await this.load()}catch(e){if(gen===this.generation)this.error=e.message}finally{if(gen===this.generation)this.revoking=false}},
    async download(){const gen=this.generation;this.exporting=true;this.error='';try{const r=await fetch(`/api/export?${this.params()}`,{headers:{'X-Actor-Token':this.actor}});if(!r.ok)throw new Error('Export failed.');const blob=await r.blob();if(gen!==this.generation)return;const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='certificates.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){if(gen===this.generation)this.error=e.message}finally{if(gen===this.generation)this.exporting=false}}
  }
}).mount('#app');
