// Desktop DR exercise: event timings and replica lag are input assumptions.
// Run: node model.mjs
const scenarios = [
  {id:"frontend",scope:"instance",quorum:true,lag:0,steps:[["detect",30],["route",5],["verify",25]]},
  {id:"az-primary",scope:"zone",quorum:true,lag:0,steps:[["detect",60],["fence",60],["promote",120],["route",60],["verify",120]]},
  {id:"region",scope:"region",quorum:true,lag:180,steps:[["detect",90],["fence",120],["promote",180],["route",180],["verify",120]]},
  {id:"partition",scope:"region",quorum:false,lag:null,steps:[["detect",90],["fence",30],["promote",180]]},
  {id:"stale-replica",scope:"region",quorum:true,lag:360,steps:[["detect",90],["fence",120],["promote",180]]}
];
function run(s) {
  let time=0, fenced=false, writer=s.scope==="instance", routed=writer,
      verified=false, blocked=null;
  const history=[];
  for(const [event,duration] of s.steps){
    time+=duration;
    if(event==="fence"){
      fenced=s.quorum;
      if(!fenced) blocked="no quorum / no fence proof";
    }
    if(event==="promote"){
      if(!fenced) blocked="no quorum / no fence proof";
      else if(s.lag===null||s.lag>300) blocked="Orders RPO > 300 s or unknown";
      else writer=true;
    }
    if(event==="route") routed=writer;
    if(event==="verify") verified=writer && routed;
    history.push({event,at_seconds:time,writer_ready:writer,routed,verified,blocked});
    if(blocked) break;
  }
  const recovery=verified?time:null;
  return {id:s.id,history,recovery_seconds:recovery,estimated_rpo_seconds:s.lag,orders_available:verified,meets_order_objectives:recovery!==null&&recovery<=900&&s.lag!==null&&s.lag<=300};
}
const results=scenarios.map(run);
if(results[3].orders_available||results[4].orders_available) throw Error("unsafe promotion");
if(results.slice(0,3).some(r=>!r.meets_order_objectives)) throw Error("expected scenario failed");
console.log(JSON.stringify(results,null,2));
