(function(root){
 const reflect=(point,center=0,axis=0)=>{const result=[...point];result[axis]=2*center-result[axis];return result};
 const counterpart=name=>name.startsWith('left_')?'right_'+name.slice(5):name.startsWith('right_')?'left_'+name.slice(6):null;
 const place=(points,name,point,enabled,mirror,center=0,axis=0)=>{const next={...points,[name]:[...point]},other=counterpart(name);if(mirror&&other&&enabled.includes(other))next[other]=reflect(point,center,axis);return next};
 const api={reflect,counterpart,place};if(typeof module!=='undefined'&&module.exports)module.exports=api;root.RigMath=api;
})(globalThis);
