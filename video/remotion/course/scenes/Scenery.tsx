import React from 'react';
import {CourseProps} from '../types';

export const Scenery: React.FC<{background: CourseProps['background']}> = ({background}) => {
  if (background === 'campus') {
    return (
      <g aria-hidden="true">
        <path d="M424 672l104-62 104 62v118H424z" fill="#c5b2a5"/>
        <path d="M409 675l119-74 119 74z" fill="#a38b84"/>
        {[443, 487, 531, 575].map((x) => (
          <rect key={x} x={x} y={700} width={23} height={52} rx={3} fill="#95b5c2"/>
        ))}
        <path d="M92 790v-91m255 91v-66" stroke="#a58d72" strokeWidth={13}/>
        <circle cx={92} cy={681} r={49} fill="#8dad91"/>
        <circle cx={347} cy={714} r={34} fill="#a4bda0"/>
      </g>
    );
  }
  if (background === 'skyline') {
    return (
      <g aria-hidden="true" fill="#a3b9c7">
        <path d="M0 789V717h68v-62h62v134zM143 789v-92h93v92zM358 789v-74h64v-48h60v122zM496 789V645h76v144zM590 789V699h128v90z"/>
        {[519, 548].map((x) => (
          <path key={x} d={`M ${x} 679v17m0 16v17m0 16v17`} stroke="#cde4eb" strokeWidth={7}/>
        ))}
      </g>
    );
  }
  return null;
};
