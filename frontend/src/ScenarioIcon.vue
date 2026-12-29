<script setup>
// 四个场景共用同一套小幅矢量插画，便于在高分屏上保持边缘清晰。
defineProps({ kind: String })
</script>

<template>
  <svg class="picture" viewBox="0 0 64 58" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <ellipse cx="31" cy="51" rx="26" ry="3.6" fill="#163e53" opacity=".08"/>
    <g v-if="kind==='trip'">
      <path d="m5 19 17-6 19 6 17-6v32l-17 6-19-6-17 6Z" fill="#9be1c7"/>
      <path d="M22 13v32l19 6V19Z" fill="#4bb398"/>
      <path d="m5 27 17-6 19 6 17-6M11 49l11-16 19 7 17-8" stroke="#e7fff6" stroke-width="3"/>
      <path d="M16 36c10-13 23 16 33-1" stroke="#087b6c" stroke-dasharray="2 3" stroke-width="2" stroke-linecap="round"/>
      <circle cx="15" cy="36" r="3" fill="#006b5f"/>
      <path d="M39 37S25 23 25 16a14 14 0 1 1 28 0c0 8-14 21-14 21Z" fill="#028473"/>
      <path d="M39 4a12 12 0 0 0-12 12c0 5 7 14 12 19" stroke="#50bfaa" stroke-width="2"/>
      <circle cx="39" cy="16" r="5.6" fill="#edfff8"/>
    </g>
    <g v-if="kind==='hotel'">
      <path d="m10 13 24-8 13 6v39H10Z" fill="#b9acf2"/>
      <path d="m10 13 24-8v45H10Z" fill="#8d7ada"/>
      <path d="m34 5 13 6v39H34Z" fill="#6958ba"/>
      <path d="M17 12V7l10-3 6 2-11 5v4" fill="#cdc5f7"/>
      <path d="m15 19 14-4m-14 11 14-4m-14 11 14-4m-14 11 14-4" stroke="#eeeaff" stroke-dasharray="4 1" stroke-width="3"/>
      <path d="m29 30 18-5 9 4v21H29Z" fill="#ddd5ff"/>
      <path d="m47 25 9 4v21h-9z" fill="#a599e7"/>
      <path d="M34 50v-9l8-2v11" fill="#6750b8"/>
      <path d="m32 36 12-3" stroke="#917cd8" stroke-dasharray="3 2" stroke-width="3"/>
      <path d="M9 50v-7m46 7v-6" stroke="#537568" stroke-width="2"/>
      <ellipse cx="9" cy="40" rx="5" ry="7" fill="#5bb698"/><ellipse cx="55" cy="41" rx="5" ry="6" fill="#68bda4"/>
    </g>
    <g v-if="kind==='traffic'">
      <path d="M4 38q12-22 25-22h29v25H30L9 43q-9 0-5-5Z" fill="#9bc8f6"/>
      <path d="M4 38q12-22 25-22h29v16H36L9 41Z" fill="#cce4ff"/>
      <path d="m13 29 7-7q4-3 12-3l-5 8Zm22-9h23v6H32Z" fill="#3263a2"/>
      <path d="M41 19v8m8-8v8" stroke="#d6edff" stroke-width="2"/>
      <path d="M5 40q15-3 24-7c4-2 9-2 12-2h17" stroke="#317bd0" stroke-width="2"/>
      <path d="m11 45 47-2M3 51l45-3" stroke="#5997d8" stroke-width="2" stroke-linecap="round"/>
      <g transform="translate(20 17) rotate(-28)">
        <path d="m0-2-5-9h4l7 7 11-1-9-13h5L28-5h9q6 0 7 4L41 1H28L12 13H8l8-12H5Z" fill="#357cd4"/>
        <path d="M0-2h43l-2 3H28L12 13H8l8-12H5Z" fill="#215fae"/>
      </g>
    </g>
    <g v-if="kind==='finance'">
      <rect x="9" y="10" width="35" height="42" rx="4" fill="#ed994b" transform="rotate(-11 9 10)"/>
      <rect x="14" y="8" width="33" height="42" rx="4" fill="#ffd7a4"/>
      <rect x="19" y="14" width="23" height="10" rx="2" fill="#fff9e9"/>
      <path d="M20 30h22M20 37h22M20 44h22" stroke="#de8939" stroke-width="4" stroke-dasharray="5 3"/>
      <circle cx="46" cy="38" r="14" fill="#d48120"/><circle cx="44" cy="36" r="14" fill="#ffb641"/>
      <circle cx="44" cy="36" r="11.3" stroke="#ffdc88" stroke-width="2"/>
      <path d="m39 30 5 6 5-6m-5 6v7m-5-7h10m-10 4h10" stroke="#fff7cc" stroke-width="2.2" stroke-linecap="round"/>
    </g>
  </svg>
</template>
