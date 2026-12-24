import * as T from 'three';

const pairs = {
  hips: ['hips','pelvis','root'], spine: ['spine','spine01','spine1','chest'],
  head: ['head','head01'],
};
const limbs = {
  arm: ['upperarm','arm','uparm'], elbow: ['forearm','lowerarm','elbow'],
  leg: ['thigh','upleg','upperleg'], knee: ['shin','leg','calf','lowerleg'],
  foot: ['foot','ankle'],
};
for (const [role, aliases] of Object.entries(limbs)) {
  for (const [side, short] of [['left','l'],['right','r']]) {
    pairs[side+'_'+role] = aliases.flatMap(name => [side+name,name+side,short+name,name+short]);
  }
}
export const roles = Object.keys(pairs);
const normalize = name => name.toLowerCase().replace(/^(?:mixamorig\d*[:_]?|bip\d*[_ .:-]*|def[-_])/,'').replace(/[^a-z0-9]/g,'');
export function mapBones(bones) {
  const mapped = {}, used = new Set();
  for (const role of roles) {
    for (const name of pairs[role]) {
      const bone = bones.find(item => !used.has(item) && normalize(item.name)===name);
      if (!bone) continue;
      mapped[role] = bone;
      used.add(bone);
      break;
    }
  }
  return Object.keys(mapped).length?mapped:inferUprightHumanoid(bones);
}

function inferUprightHumanoid(bones) {
  if(bones.length<14||bones.length>180)return {};
  const points=new Map(bones.map(bone=>[bone,bone.getWorldPosition(new T.Vector3())]));
  const bounds=new T.Box3().setFromPoints([...points.values()]);
  const h=bounds.max.y-bounds.min.y,center=(bounds.min.x+bounds.max.x)/2;
  if(h<=0||bounds.max.z-bounds.min.z>h*.45)return {};
  const pos=bone=>points.get(bone);
  const children=bone=>bone.children.filter(child=>points.has(child));
  function chainTo(root,target){
    const chain=[];let item=target;
    while(item&&item!==root){chain.unshift(item);item=item.parent}
    return item===root?chain:[];
  }
  function closest(items, metric){return items.reduce((best,item)=>!best||metric(item)<metric(best)?item:best,null)}
  for(const hips of bones.filter(b=>Math.abs(pos(b).x-center)<h*.1 && pos(b).y-bounds.min.y>h*.35 && bounds.max.y-pos(b).y>h*.28)){
    const headTip=closest(bones.filter(b=>pos(b).y>bounds.max.y-h*.08 && Math.abs(pos(b).x-center)<h*.1 && chainTo(hips,b).length),b=>-pos(b).y);
    if(!headTip)continue;
    const trunk=chainTo(hips,headTip);
    if(trunk.length<3||trunk.some(b=>Math.abs(pos(b).x-center)>h*.14))continue;
    const result={hips,spine:trunk[Math.floor(trunk.length*.35)],head:trunk.at(-2)};
    const measures=[];
    for(const [side,sign] of [['left',1],['right',-1]]){
      const lateral=b=>sign*(pos(b).x-pos(hips).x);
      const branches=children(hips).filter(b=>!trunk.includes(b)&&lateral(b)>h*.018);
      const footTip=closest(bones.filter(b=>pos(b).y<bounds.min.y+h*.16 && lateral(b)>h*.018 &&
        branches.includes(chainTo(hips,b)[0])),b=>pos(b).y);
      if(!footTip)break;
      const leg=chainTo(hips,footTip),span=pos(leg[0]).y-pos(footTip).y;
      if(leg.length<3||span<h*.30)break;
      const knee=closest(leg.slice(1,-1),b=>Math.abs(pos(leg[0]).y-pos(b).y-span*.50));
      const foot=closest(leg.slice(leg.indexOf(knee)+1),b=>Math.abs(pos(leg[0]).y-pos(b).y-span*.91));
      const armTip=closest(bones.filter(b=>lateral(b)>h*.22&&pos(b).y>pos(hips).y+h*.04&&
        trunk.some(node=>chainTo(node,b).length&&!trunk.includes(b))),b=>-lateral(b));
      if(!armTip)break;
      const shoulder=trunk.findLast(b=>chainTo(b,armTip).length),arm=chainTo(shoulder,armTip);
      if(arm.length<3)break;
      const extent=lateral(armTip);
      const upper=closest(arm.slice(0,-2),b=>Math.abs(lateral(b)-extent*.23));
      const lower=closest(arm.slice(arm.indexOf(upper)+1,-1),b=>Math.abs(lateral(b)-extent*.66));
      if(!lower||!foot)break;
      result[side+'_leg']=leg[0];result[side+'_knee']=knee;result[side+'_foot']=foot;
      result[side+'_arm']=upper;result[side+'_elbow']=lower;
      measures.push([span,extent]);
    }
    if(measures.length===2&&measures[0].every((n,i)=>Math.abs(n-measures[1][i])<=h*.12))return result;
  }
  return {};
}

const torso = ['spine'], arms = ['left_arm','right_arm'], legs = ['left_leg','right_leg','left_knee','right_knee'];
// Original procedural poses. Tuple: duration, required roles, motion family, amplitude, cycles.
export const library = {
  'Idle': [3,torso,'idle',1,1],
  'Breathing': [4,torso,'idle',1.7,1],
  'Walk': [1.2,legs,'gait',.65,1],
  'Run': [.75,legs,'gait',1.15,1],
  'Sprint': [.6,legs,'gait',1.45,1],
  'Sneak': [1.8,legs,'gait',.42,1],
  'Turn in place': [1.2,['hips',...legs],'turn',1,1],
  'Jump': [1.2,['hips',...legs],'jump',1,1],
  'Landing': [.7,legs,'crouch',.8,1],
  'Crouch': [1.8,legs,'crouch',1,1],
  'Wave': [2.4,['right_arm','right_elbow'],'wave',1,3],
  'Point': [1.8,['right_arm'],'point',1,1],
  'Look around': [3,['head'],'look',1,1],
  'Sit down': [1.6,legs,'sit',1,1],
  'Stand up': [1.6,legs,'sit',1,-1],
  'Pick up': [2.4,[...legs,...arms],'reach',1,1],
  'Carry': [1.2,[...legs,...arms],'carry',1,1],
  'Push': [1.5,arms,'push',1,1],
  'Pull': [1.5,arms,'push',-1,1],
};
export function compatible(mapping, required) {
  if (required.some(role=>!mapping[role]) || new Set(Object.values(mapping)).size!==Object.values(mapping).length) return false;
  for (const side of ['left','right']) {
    for (const [parentRole, childRole] of [['arm','elbow'],['leg','knee'],['knee','foot']]) {
      const parent = mapping[side+'_'+parentRole], child = mapping[side+'_'+childRole];
      if (!parent || !child) continue;
      let cursor = child.parent;
      while (cursor && cursor!==parent) cursor=cursor.parent;
      if (!cursor) return false;
    }
  }
  return true;
}

const ease = t=>t*t*(3-2*t);
function pose(type,t,amp,cycles) {
  const phase=t*Math.PI*2, wave=Math.sin(phase), pulse=Math.sin(t*Math.PI)**2;
  const rotations={}, set=(role,x=0,y=0,z=0)=>rotations[role]=[x,y,z];
  let lift=0;
  for (const [side, sign] of [['left',1],['right',-1]]) {
    const stride=sign*wave;
    if (['gait','carry','turn'].includes(type)) {
      set(side+'_leg',.54*stride*amp);
      set(side+'_knee',.78*Math.max(0,-stride)*amp);
      set(side+'_foot',-.22*stride*amp);
      set(side+'_arm',type==='carry'?-.92:-.38*stride*amp);
      set(side+'_elbow',type==='carry'?-.85:-.20-.16*Math.max(0,stride)*amp);
    }
    if (['jump','crouch','sit','reach'].includes(type)) {
      const amount=type==='sit'?ease(cycles<0?1-t:t):pulse;
      const bend=amount*amp*(type==='sit'?1.25:.78);
      set(side+'_leg',-bend);
      set(side+'_knee',bend*(type==='sit'?1.2:1.65));
      set(side+'_foot',-bend*.48);
      if(type==='jump'||type==='reach')set(side+'_arm',-bend*(type==='jump'?1.65:1.2));
    }
  }
  if(type==='idle'){set('spine',.027*wave*amp,0,.017*wave);set('head',-.012*wave);}
  if(type==='gait'){set('spine',-.08*amp,.10*wave*amp);lift=.024*Math.abs(wave)*amp;}
  if(type==='turn')set('hips',0,Math.PI/2*ease(t));
  if(type==='jump'){lift=.20*pulse;set('spine',-.18*pulse);}
  if(type==='crouch'||type==='reach'||type==='sit'){lift=-(type==='sit'?ease(cycles<0?1-t:t):pulse)*.16*amp;set('spine',.2*pulse);}
  if(type==='wave'){set('right_arm',-.40*pulse,0,-1.60*pulse);set('right_elbow',-.65*pulse,.42*Math.sin(phase*cycles)*pulse);}
  if(type==='point')set('right_arm',-1.40*pulse);
  if(type==='look')set('head',.09*pulse,.57*wave);
  if(type==='push'){for(const side of ['left','right']){set(side+'_arm',-.72-.56*pulse*amp);set(side+'_elbow',-.50+.38*pulse*amp);}set('spine',.16*pulse*amp);}
  return {rotations,lift};
}

export function makeClip(name,mapping,{speed=1,start=0,end=1,height=1,groundMotion=false}={}) {
  const definition=library[name];
  if(!definition)throw new Error('Choose a built-in animation.');
  const [seconds,required,type,amp,cycles]=definition;
  if(!compatible(mapping,required))throw new Error('Map the required bones for '+name+': '+required.join(', ')+'.');
  if(!Number.isFinite(speed)||speed<.25||speed>3||!Number.isFinite(start)||!Number.isFinite(end)||start<0||end>1||end-start<.02)throw new Error('Check the speed and trim range.');
  const duration=seconds*(end-start)/speed, steps=Math.max(2,Math.ceil(duration*30));
  const times=Array.from({length:steps+1},(_,i)=>i/steps*duration);
  const poses=times.map((_,i)=>pose(type,start+(end-start)*i/steps,amp,cycles));
  const tracks=[];
  for(const [role,bone] of Object.entries(mapping)) {
    const samples=poses.map(p=>p.rotations[role]);
    if(samples.some(Boolean)) {
      const basis=bone.getWorldQuaternion(new T.Quaternion()), inverse=basis.clone().invert(), rest=bone.quaternion.clone();
      const values=samples.flatMap(sample=>{
        const delta=new T.Quaternion().setFromEuler(new T.Euler(...(sample||[0,0,0]),'XYZ'));
        return rest.clone().multiply(inverse).multiply(delta).multiply(basis).normalize().toArray();
      });
      tracks.push(new T.QuaternionKeyframeTrack(bone.uuid+'.quaternion',times,values));
    }
  }
  if(mapping.hips&&(poses.some(p=>p.lift)||groundMotion&&['gait','carry'].includes(type))) {
    const root=mapping.hips, parent=root.parent;
    const inverse=parent?parent.matrixWorld.clone().invert():new T.Matrix4();
    const world=root.getWorldPosition(new T.Vector3());
    const values=poses.flatMap((p,i)=>world.clone().add(new T.Vector3(0,p.lift*height,
      groundMotion&&['gait','carry'].includes(type)?(end-start)*i/steps*height*.42*amp:0)).applyMatrix4(inverse).toArray());
    tracks.push(new T.VectorKeyframeTrack(root.uuid+'.position',times,values));
  }
  if(!tracks.length)throw new Error('No compatible animation tracks.');
  return new T.AnimationClip(name,duration,tracks);
}

export function retargetRotations(sourceRoot, sourceClip, source, target) {
  const tracks=[];
  sourceRoot.updateMatrixWorld(true);
  for(const role of roles) {
    const from=source[role],to=target[role];
    if(!from||!to)continue;
    const track=sourceClip.tracks.find(item=>{
      const binding=T.PropertyBinding.parseTrackName(item.name);
      return binding.propertyName==='quaternion'&&T.PropertyBinding.findNode(sourceRoot,binding.nodeName)===from;
    });
    if(!track||track.getValueSize()!==4)continue;
    const sourceBasis=from.getWorldQuaternion(new T.Quaternion()),targetBasis=to.getWorldQuaternion(new T.Quaternion());
    const transfer=targetBasis.clone().invert().multiply(sourceBasis),back=transfer.clone().invert();
    const invRest=from.quaternion.clone().invert(),rest=to.quaternion.clone();
    const values=[];
    for(let offset=0;offset<track.values.length;offset+=4) {
      const delta=invRest.clone().multiply(new T.Quaternion().fromArray(track.values,offset));
      values.push(...rest.clone().multiply(transfer).multiply(delta).multiply(back).normalize().toArray());
    }
    tracks.push(new T.QuaternionKeyframeTrack(to.uuid+'.quaternion',track.times,values));
  }
  if(!tracks.length)throw new Error('No compatible named rotation tracks. Check both bone mappings.');
  return new T.AnimationClip(sourceClip.name+' · Retargeted',sourceClip.duration,tracks);
}
