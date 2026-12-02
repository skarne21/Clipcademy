import React from 'react';
import {Beat, Target} from '../../src/types';
import {BOARD} from '../../src/theme';

const DRAW_CUES = new Set(['reveal', 'reveal_plain', 'reveal_example', 'show_myth', 'show_fact',
  'highlight', 'check', 'connect']);

export const WhiteboardStrokes: React.FC<{t: number; events: Beat[]; targets: Record<string, Target>}> =
  ({t, events, targets}) => (
    <g aria-hidden="true" fill="none" stroke="#347f97" strokeWidth={4} strokeLinecap="round">
      {events.filter((event) => DRAW_CUES.has(event.action) && t >= event.t).map((event, i) => {
        const progress = Math.min(1, (t - event.t) / .38);
        if (event.action === 'connect') {
          const [start, end] = event.arg.split('-').map((key) => targets[key]);
          if (start && end) {
            return <path key={i} d={`M${start.x} ${start.y} L${end.x} ${end.y}`}
              pathLength={1} strokeDasharray={1} strokeDashoffset={1 - progress} opacity={.65} />;
          }
        }
        const target = targets[event.arg];
        const x = target?.x ?? BOARD.w / 2;
        const y = target ? target.y + target.ry + 9 : BOARD.h - 18;
        const width = Math.min(target?.rx ?? 36, 48);
        const left = Math.max(12, x - width), right = Math.min(BOARD.w - 12, x + width);
        return <path key={i} d={`M${left} ${y} Q${x} ${y + 7} ${right} ${y}`}
          pathLength={1} strokeDasharray={1} strokeDashoffset={1 - progress} opacity={.65} />;
      })}
    </g>
  );

const PROP_SHAPES: Record<string, React.ReactNode> = {
  beaker: <><path d="M10 5h48v9l-8 8v44q0 8-8 8H18q-8 0-8-8V5z" fill="#c5eef3" />
    <path d="M14 47q14-8 32 0v17H14z" fill="#46a58b" stroke="none"/></>,
  magnifier: <><circle cx={28} cy={29} r={22} fill="#bdebf1"/><path d="M44 45l21 22" strokeWidth={10}/></>,
  book: <><path d="M3 15q22-9 32 0 14-9 33 0v44q-22-7-33 1-14-8-32-1z" fill="#f0d29c"/>
    <path d="M35 15v45M11 29h15m18 0h15M11 41h15m18 0h15"/></>,
  ruler: <><rect x={4} y={20} width={64} height={26} rx={4} fill="#f4cb68"/>
    <path d="M12 21v12m12-12v8m12-8v12m12-12v8m12-8v12"/></>,
};

const ACCESSORIES: Record<string, string> = {
  nerd: 'M103 585h20v12h-20zM137 585h20v12h-20zM123 588h14',
  strict_teacher: 'M122 666l8 4 8-4v10l-8-4-8 4z',
  chill_brother: 'M112 657q18 13 36 0l-7 11h-22z',
  jock: 'M102 567h56l-6 9h-44z',
  caring_uncle: 'M115 658l15 8-6 11-12-9zm30 0l-15 8 6 11 12-9z',
  commentator: 'M105 589v15h10m40-15v15h-10l-8 9',
  storyteller: 'M114 660h32v12h-32zM135 666v25h9v-25',
  trailer: 'M111 658l19 10 19-10-10 32h-18z',
  detective: 'M101 568l12-13h32l13 13zM96 571h68',
};

export const CharacterAccessory: React.FC<{id: string; color: string; t: number}> = ({id, color, t}) => (
  <path aria-hidden="true" d={ACCESSORIES[id]} fill={color} stroke="#253c40" strokeWidth={2}
    strokeLinejoin="round" transform={`translate(0 ${2 * Math.sin(t * 2.4)})`} />
);

export const SpokenProp: React.FC<{t: number; events: Beat[]}> = ({t, events}) => {
  const cues = events.filter((event) => event.action === 'prop' && event.t <= t);
  const cue = cues[cues.length - 1];
  const shape = cue && PROP_SHAPES[cue.arg];
  if (!cue || !shape || t - cue.t > 2.5) return null;
  const progress = Math.min(1, (t - cue.t) / .25);
  return <g aria-hidden="true" transform={`translate(176 ${681 + 10 * (1 - progress)})`}
    opacity={progress} stroke="#253c40" strokeWidth={3} strokeLinejoin="round" strokeLinecap="round">{shape}</g>;
};
