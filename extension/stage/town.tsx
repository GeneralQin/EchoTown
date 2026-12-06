import React from 'react';
import {createRoot} from 'react-dom/client';
import TownStage from '../../EchoTown/web/src/game/TownStage';
import {CAST} from '../../EchoTown/web/src/game/cast';

// The extension stages the three archive scenes on the original game's map.
const blocking = {
  review: {resident: 'plaza', teacher: 'plaza', guard: 'archive', mayor: 'hall', doctor: 'clinic'},
  seal: {resident: 'archive', teacher: 'archive', guard: 'archive', mayor: 'hall', doctor: 'clinic'},
  family: {resident: 'archive', teacher: 'road_w', guard: 'guard', mayor: 'hall', doctor: 'clinic'},
};
const container = document.getElementById('branch-town-stage');
if (container) {
  const root = createRoot(container);
  function paint() {
    const stage = container!.dataset.stage || 'review';
    const places = blocking[stage as keyof typeof blocking] || blocking.review;
    const role = container!.dataset.role || 'resident';
    const actors = CAST.map(({id,name}) => ({id, name, place: places[id], mine: role === id}));
    root.render(<TownStage actors={actors} selectedId={role} camera={{mode:'focus',place:stage === 'review' ? 'plaza' : 'archive'}}
      interactive onActorClick={id => {
        const pick = document.getElementById('role') as HTMLSelectElement | null;
        if (pick && !pick.disabled && Array.from(pick.options).some(item=>item.value===id) && pick.value!==id) {
          pick.value=id;
          pick.dispatchEvent(new Event('change',{bubbles:true}));
        }
      }} />);
  }
  window.addEventListener('branch-scene-change',paint);
  paint();
}
