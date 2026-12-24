/** Static silk landscapes copied from the authoritative design boards. */
const art = {
  "chat": `<div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: linear-gradient(to top, var(--water) 0, var(--water) 306px, var(--paper) 378px, var(--sky) 900px)"></div>
  <svg aria-hidden="true" width="1440" height="900" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMax slice" style="position: absolute; width: 100%; height: 100%; left: 0; bottom: 0; z-index: 0; display: block; overflow: visible; pointer-events: none; opacity: 1">
    <defs>

      <filter id="yqd-wet-near" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.018 0.05" numOctaves="3" seed="4" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="7" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="0.7"></feGaussianBlur>
      </filter>

      <radialGradient id="yqd-mistg">
        <stop offset="0" style="stop-color: var(--mist); stop-opacity: 1"></stop>
        <stop offset="0.42" style="stop-color: var(--mist); stop-opacity: 0.72"></stop>
        <stop offset="0.75" style="stop-color: var(--mist); stop-opacity: 0.24"></stop>
        <stop offset="1" style="stop-color: var(--mist); stop-opacity: 0"></stop>
      </radialGradient>
      <linearGradient id="yqd-fade-main" gradientUnits="userSpaceOnUse" x1="0" y1="196" x2="0" y2="500">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="0.45" stop-color="#fff" stop-opacity="0.62"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <linearGradient id="yqd-fade-near" gradientUnits="userSpaceOnUse" x1="0" y1="388" x2="0" y2="566">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <mask id="yqd-mk-main" maskUnits="userSpaceOnUse" x="-200" y="0" width="1100" height="900"><rect x="-200" y="0" width="1100" height="900" fill="url(#yqd-fade-main)"></rect></mask>
      <mask id="yqd-mk-near" maskUnits="userSpaceOnUse" x="-200" y="0" width="1100" height="900"><rect x="-200" y="0" width="1100" height="900" fill="url(#yqd-fade-near)"></rect></mask>
    </defs>

    <g mask="url(#yqd-mk-main)">
      <path filter="url(#yqd-wet-near)" d="M-60 620 L -60 306 C -20 300, 10 290, 40 270 C 70 250, 100 226, 134 208 C 160 194, 184 196, 206 210 C 226 222, 246 230, 270 236 C 296 242, 318 254, 340 268 C 372 288, 404 310, 436 334 C 466 358, 494 388, 524 420 C 554 452, 596 478, 660 500 L 660 620 Z" style="fill: var(--m2)"></path>
    </g>

    <g mask="url(#yqd-mk-near)">
      <path filter="url(#yqd-wet-near)" d="M-60 620 L -60 432 C -10 424, 30 404, 76 396 C 118 389, 150 402, 188 414 C 230 427, 270 434, 312 446 C 346 456, 374 470, 404 488 C 434 506, 468 528, 520 566 L 520 620 Z" style="fill: var(--m3)"></path>
    </g>

    <g>
      <ellipse cx="330" cy="512" rx="520" ry="62" style="fill: url(#yqd-mistg); opacity: 0.95"></ellipse>
      <ellipse cx="190" cy="352" rx="290" ry="30" style="fill: url(#yqd-mistg); opacity: 0.55"></ellipse>
    </g>

    <g style="fill: var(--ripple)">
      <path d="M396 664 q 60 -1.5 120 0 q -60 0.83 -120 0 Z"></path>
      <path d="M404 770 q 48 -1.4 96 0 q -48 0.77 -96 0 Z"></path>
    </g>
  </svg>
  <svg aria-hidden="true" width="1440" height="900" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMax slice" style="position: absolute; width: 100%; height: 100%; left: 0; bottom: 0; z-index: 0; display: block; overflow: visible; pointer-events: none; opacity: 1">
    <defs>
      <filter id="yqd-wet-far" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.012 0.04" numOctaves="2" seed="11" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="9" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="2.2"></feGaussianBlur>
      </filter>
      <filter id="yqd-wet-isle" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.018 0.05" numOctaves="3" seed="7" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="7" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="0.7"></feGaussianBlur>
      </filter>
      <radialGradient id="yqd-mistg-r">
        <stop offset="0" style="stop-color: var(--mist); stop-opacity: 1"></stop>
        <stop offset="0.42" style="stop-color: var(--mist); stop-opacity: 0.72"></stop>
        <stop offset="0.75" style="stop-color: var(--mist); stop-opacity: 0.24"></stop>
        <stop offset="1" style="stop-color: var(--mist); stop-opacity: 0"></stop>
      </radialGradient>
      <linearGradient id="yqd-fade-far" gradientUnits="userSpaceOnUse" x1="0" y1="490" x2="0" y2="584">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <linearGradient id="yqd-fade-isle" gradientUnits="userSpaceOnUse" x1="0" y1="740" x2="0" y2="880">
        <stop offset="0" stop-color="#fff" stop-opacity="1"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>

      <linearGradient id="yqd-crest-isle" gradientUnits="userSpaceOnUse" x1="0" y1="700" x2="0" y2="800">
        <stop offset="0" style="stop-color: var(--m4)"></stop>
        <stop offset="1" style="stop-color: var(--m3)"></stop>
      </linearGradient>
      <mask id="yqd-mk-far" maskUnits="userSpaceOnUse" x="300" y="0" width="1900" height="900"><rect x="300" y="0" width="1900" height="900" fill="url(#yqd-fade-far)"></rect></mask>
      <mask id="yqd-mk-isle" maskUnits="userSpaceOnUse" x="300" y="0" width="1900" height="900"><rect x="300" y="0" width="1900" height="900" fill="url(#yqd-fade-isle)"></rect></mask>
    </defs>

    <g mask="url(#yqd-mk-far)">
      <path filter="url(#yqd-wet-far)" d="M600 566 C 660 554, 720 542, 780 535 C 826 530, 852 512, 890 507 C 924 503, 948 518, 982 520 C 1024 522, 1056 498, 1098 492 C 1132 488, 1158 503, 1196 509 C 1250 517, 1302 528, 1362 536 C 1440 546, 1560 550, 1760 554 L 1760 600 L 600 600 Z" style="fill: var(--m1)"></path>
    </g>

    <g mask="url(#yqd-mk-isle)">
      <path filter="url(#yqd-wet-isle)" d="M940 890 C 1000 864, 1060 834, 1104 808 C 1128 794, 1146 772, 1160 750 C 1170 734, 1180 718, 1196 708 C 1208 700, 1220 698, 1232 701 C 1246 705, 1256 716, 1270 718 C 1284 720, 1296 710, 1312 708 C 1330 706, 1352 716, 1378 724 C 1430 736, 1500 744, 1580 750 C 1660 756, 1740 760, 1840 763 L 1840 890 L 940 890 Z" style="fill: url(#yqd-crest-isle)"></path>
    </g>
    <g>
      <ellipse cx="1080" cy="580" rx="820" ry="54" style="fill: url(#yqd-mistg-r); opacity: 0.88"></ellipse>
      <ellipse cx="1240" cy="824" rx="400" ry="30" style="fill: url(#yqd-mistg-r); opacity: 0.72"></ellipse>
    </g>
    <g style="fill: var(--ripple)">
      <path d="M1300 612 q 55 -1.5 110 0 q -55 0.83 -110 0 Z"></path>
      <path d="M1340 676 q 60 -1.6 120 0 q -60 0.9 -120 0 Z"></path>
      <path d="M1306 862 q 65 -1.6 130 0 q -65 0.88 -130 0 Z"></path>
    </g>
  </svg>

  <svg aria-hidden="true" width="100%" height="100%" preserveAspectRatio="none" style="position: absolute; left: 0; top: 0; width: 100%; height: 100%; z-index: 0; display: block; pointer-events: none; mix-blend-mode: overlay; opacity: 0.1">
    <filter id="yqd-paper-noise" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="1" seed="3" stitchTiles="stitch"></feTurbulence>
      <feColorMatrix type="matrix" values="1 0 0 0 0  1 0 0 0 0  1 0 0 0 0  0 0 0 0 1"></feColorMatrix>
    </filter>
    <rect width="100%" height="100%" filter="url(#yqd-paper-noise)"></rect>
  </svg>

  <div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: repeating-linear-gradient(0deg, var(--weave) 0 1px, transparent 1px 3px), repeating-linear-gradient(90deg, var(--weave) 0 1px, transparent 1px 3px)"></div>`,
  "mobile": `<div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: linear-gradient(to bottom, var(--sky) 0, var(--paper) 40%, var(--water) 50%, var(--water) 100%)"></div>
  <svg aria-hidden="true" width="100%" height="300" viewBox="0 0 390 300" preserveAspectRatio="xMidYMin slice" style="position: absolute; left: 0; top: env(safe-area-inset-top, 0px); width: 100%; z-index: 0; display: block; overflow: visible; pointer-events: none; opacity: 1">
    <defs>
      <filter id="yqm-wet-near" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.018 0.05" numOctaves="3" seed="4" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="7" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="0.7"></feGaussianBlur>
      </filter>
      <linearGradient id="yqm-fade-peak" gradientUnits="userSpaceOnUse" x1="0" y1="20" x2="0" y2="176">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="0.52" stop-color="#fff" stop-opacity="0.8"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <mask id="yqm-mk-peak" maskUnits="userSpaceOnUse" x="-60" y="-20" width="520" height="340"><rect x="-60" y="-20" width="520" height="340" fill="url(#yqm-fade-peak)"></rect></mask>
      <radialGradient id="yqm-mistg">
        <stop offset="0" style="stop-color: var(--mist); stop-opacity: 1"></stop>
        <stop offset="0.42" style="stop-color: var(--mist); stop-opacity: 0.72"></stop>
        <stop offset="0.75" style="stop-color: var(--mist); stop-opacity: 0.24"></stop>
        <stop offset="1" style="stop-color: var(--mist); stop-opacity: 0"></stop>
      </radialGradient>
    </defs>
    <g mask="url(#yqm-mk-peak)">
      <path filter="url(#yqm-wet-near)" d="M430 260 L 430 44 C 410 36, 392 22, 366 20 C 344 18, 328 32, 310 46 C 294 58, 280 72, 264 84 C 248 96, 228 108, 206 122 C 182 137, 152 152, 114 166 C 82 178, 42 190, -20 202 L -20 260 Z" style="fill: var(--m2)"></path>
    </g>
    <ellipse cx="160" cy="180" rx="280" ry="38" style="fill: url(#yqm-mistg); opacity: 0.9"></ellipse>
  </svg>
  <svg aria-hidden="true" width="100%" height="340" viewBox="0 0 390 340" preserveAspectRatio="xMidYMax slice" style="position: absolute; left: 0; bottom: env(safe-area-inset-bottom, 0px); width: 100%; z-index: 0; display: block; overflow: visible; pointer-events: none; opacity: 1">
    <defs>
      <filter id="yqm-wet-foot" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.018 0.05" numOctaves="3" seed="7" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="7" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="0.7"></feGaussianBlur>
      </filter>
      <linearGradient id="yqm-fade-foot" gradientUnits="userSpaceOnUse" x1="0" y1="54" x2="0" y2="330">
        <stop offset="0" stop-color="#fff" stop-opacity="1"></stop>
        <stop offset="0.5" stop-color="#fff" stop-opacity="0.85"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0.4"></stop>
      </linearGradient>
      <linearGradient id="yqm-crest-foot" gradientUnits="userSpaceOnUse" x1="0" y1="55" x2="0" y2="140">
        <stop offset="0" style="stop-color: var(--m4)"></stop>
        <stop offset="1" style="stop-color: var(--m3)"></stop>
      </linearGradient>
      <mask id="yqm-mk-foot" maskUnits="userSpaceOnUse" x="-60" y="0" width="520" height="380"><rect x="-60" y="0" width="520" height="380" fill="url(#yqm-fade-foot)"></rect></mask>
      <radialGradient id="yqm-mistg-b">
        <stop offset="0" style="stop-color: var(--mist); stop-opacity: 1"></stop>
        <stop offset="0.42" style="stop-color: var(--mist); stop-opacity: 0.72"></stop>
        <stop offset="0.75" style="stop-color: var(--mist); stop-opacity: 0.24"></stop>
        <stop offset="1" style="stop-color: var(--mist); stop-opacity: 0"></stop>
      </radialGradient>
    </defs>
    <g mask="url(#yqm-mk-foot)">
      <path filter="url(#yqm-wet-foot)" d="M-30 200 C 40 180, 110 154, 170 132 C 196 122, 214 114, 228 104 C 238 96.5, 245 84, 256 75 C 272 64, 316 58, 360 56 C 380 55, 400 54, 430 54 L 430 360 L -30 360 Z" style="fill: url(#yqm-crest-foot)"></path>
    </g>
    <ellipse cx="60" cy="96" rx="230" ry="34" style="fill: url(#yqm-mistg-b); opacity: 0.85"></ellipse>
    <g style="fill: var(--ripple)">
      <path d="M210 300 q 70 -2 140 0 q -70 1.1 -140 0 Z"></path>
    </g>
  </svg>

  <svg aria-hidden="true" width="100%" height="100%" preserveAspectRatio="none" style="position: absolute; left: 0; top: 0; width: 100%; height: 100%; z-index: 0; display: block; pointer-events: none; mix-blend-mode: overlay; opacity: 0.1">
    <filter id="yqm-grain" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="1" seed="3" stitchTiles="stitch"></feTurbulence>
      <feColorMatrix type="matrix" values="1 0 0 0 0  1 0 0 0 0  1 0 0 0 0  0 0 0 0 1"></feColorMatrix>
    </filter>
    <rect width="100%" height="100%" filter="url(#yqm-grain)"></rect>
  </svg>
  <div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: repeating-linear-gradient(0deg, var(--weave) 0 1px, transparent 1px 3px), repeating-linear-gradient(90deg, var(--weave) 0 1px, transparent 1px 3px)"></div>`,
  "page": `<div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: linear-gradient(to top, var(--water) 0, var(--water) 306px, var(--paper) 378px, var(--sky) 900px)"></div>
  <svg aria-hidden="true" width="100%" height="100%" viewBox="0 0 2600 900" preserveAspectRatio="xMidYMax slice" style="position: absolute; left: 0; top: 0; width: 100%; height: 100%; z-index: 0; display: block; overflow: visible; pointer-events: none; opacity: 1">
    <defs>

      <filter id="yqa-wet-near" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.018 0.05" numOctaves="3" seed="4" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="7" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="0.7"></feGaussianBlur>
      </filter>
      <radialGradient id="yqa-mistg">
        <stop offset="0" style="stop-color: var(--mist); stop-opacity: 1"></stop>
        <stop offset="0.42" style="stop-color: var(--mist); stop-opacity: 0.72"></stop>
        <stop offset="0.75" style="stop-color: var(--mist); stop-opacity: 0.24"></stop>
        <stop offset="1" style="stop-color: var(--mist); stop-opacity: 0"></stop>
      </radialGradient>
      <linearGradient id="yqa-fade-main" gradientUnits="userSpaceOnUse" x1="0" y1="240" x2="0" y2="544">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="0.45" stop-color="#fff" stop-opacity="0.62"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <linearGradient id="yqa-fade-near" gradientUnits="userSpaceOnUse" x1="0" y1="388" x2="0" y2="566">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <mask id="yqa-mk-main" maskUnits="userSpaceOnUse" x="0" y="0" width="2600" height="900"><rect x="0" y="0" width="2600" height="900" fill="url(#yqa-fade-main)"></rect></mask>
      <mask id="yqa-mk-near" maskUnits="userSpaceOnUse" x="0" y="0" width="2600" height="900"><rect x="0" y="0" width="2600" height="900" fill="url(#yqa-fade-near)"></rect></mask>
    </defs>

    <g mask="url(#yqa-mk-main)">
      <path filter="url(#yqa-wet-near)" d="M2600 620 L 2600 436 C 2100 424, 1800 408, 1640 394 C 1540 384, 1460 362, 1400 350 C 1360 344, 1330 334, 1300 314 C 1270 294, 1240 270, 1206 252 C 1180 238, 1156 240, 1134 254 C 1114 266, 1094 274, 1070 280 C 1044 286, 1022 298, 1000 312 C 968 332, 936 354, 904 378 C 874 402, 846 432, 816 464 C 786 496, 744 522, 680 544 L 680 620 Z" style="fill: var(--m2)"></path>
    </g>

    <g mask="url(#yqa-mk-near)">
      <path filter="url(#yqa-wet-near)" d="M2600 620 L 2600 470 C 2100 466, 1700 452, 1400 432 C 1350 424, 1310 404, 1264 396 C 1222 389, 1190 402, 1152 414 C 1110 427, 1070 434, 1028 446 C 994 456, 966 470, 936 488 C 906 506, 872 528, 820 566 L 820 620 Z" style="fill: var(--m3)"></path>
    </g>

    <g>
      <ellipse cx="1010" cy="512" rx="520" ry="62" style="fill: url(#yqa-mistg); opacity: 0.95"></ellipse>
      <ellipse cx="1150" cy="388" rx="290" ry="30" style="fill: url(#yqa-mistg); opacity: 0.55"></ellipse>
    </g>

    <g style="fill: var(--ripple)">
      <path d="M1262 612 q 55 -1.5 110 0 q -55 0.83 -110 0 Z"></path>
      <path d="M1290 676 q 60 -1.6 120 0 q -60 0.9 -120 0 Z"></path>
      <path d="M1010 852 q 65 -1.6 130 0 q -65 0.88 -130 0 Z"></path>
    </g>
  </svg>

  <svg aria-hidden="true" width="100%" height="100%" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMax slice" style="position: absolute; left: 0; bottom: 0; width: 100%; height: 100%; z-index: 0; display: block; overflow: visible; pointer-events: none; opacity: 1">
    <defs>
      <filter id="yqa-wet-isle" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.018 0.05" numOctaves="3" seed="7" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="7" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="0.7"></feGaussianBlur>
      </filter>
      <radialGradient id="yqa-mistg-b">
        <stop offset="0" style="stop-color: var(--mist); stop-opacity: 1"></stop>
        <stop offset="0.42" style="stop-color: var(--mist); stop-opacity: 0.72"></stop>
        <stop offset="0.75" style="stop-color: var(--mist); stop-opacity: 0.24"></stop>
        <stop offset="1" style="stop-color: var(--mist); stop-opacity: 0"></stop>
      </radialGradient>
      <linearGradient id="yqa-fade-isle" gradientUnits="userSpaceOnUse" x1="0" y1="820" x2="0" y2="960">
        <stop offset="0" stop-color="#fff" stop-opacity="1"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>

      <linearGradient id="yqa-crest-isle" gradientUnits="userSpaceOnUse" x1="0" y1="780" x2="0" y2="880">
        <stop offset="0" style="stop-color: var(--m4)"></stop>
        <stop offset="1" style="stop-color: var(--m3)"></stop>
      </linearGradient>
      <mask id="yqa-mk-isle" maskUnits="userSpaceOnUse" x="-700" y="0" width="1400" height="1000"><rect x="-700" y="0" width="1400" height="1000" fill="url(#yqa-fade-isle)"></rect></mask>
    </defs>
    <g mask="url(#yqa-mk-isle)">
      <path filter="url(#yqa-wet-isle)" d="M332 970 C 272 944, 212 914, 168 888 C 144 874, 126 852, 112 830 C 102 814, 92 798, 76 788 C 64 780, 52 778, 40 781 C 26 785, 16 796, 2 798 C -12 800, -24 790, -40 788 C -58 786, -80 796, -106 804 C -158 816, -228 824, -308 830 C -388 836, -468 840, -568 843 L -568 970 L 332 970 Z" style="fill: url(#yqa-crest-isle)"></path>
    </g>
    <ellipse cx="150" cy="900" rx="320" ry="28" style="fill: url(#yqa-mistg-b); opacity: 0.72"></ellipse>
    <g style="fill: var(--ripple)">
      <path d="M380 876 q 48 -1.4 96 0 q -48 0.77 -96 0 Z"></path>
    </g>
  </svg>

  <svg aria-hidden="true" width="100%" height="100%" preserveAspectRatio="none" style="position: absolute; left: 0; top: 0; width: 100%; height: 100%; z-index: 0; display: block; pointer-events: none; mix-blend-mode: overlay; opacity: 0.1">
    <filter id="yqa-grain" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="1" seed="3" stitchTiles="stitch"></feTurbulence>
      <feColorMatrix type="matrix" values="1 0 0 0 0  1 0 0 0 0  1 0 0 0 0  0 0 0 0 1"></feColorMatrix>
    </filter>
    <rect width="100%" height="100%" filter="url(#yqa-grain)"></rect>
  </svg>

  <div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: repeating-linear-gradient(0deg, var(--weave) 0 1px, transparent 1px 3px), repeating-linear-gradient(90deg, var(--weave) 0 1px, transparent 1px 3px)"></div>`,
  "login": `<div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: linear-gradient(to top, var(--water) 0, var(--water) 30%, var(--paper) 48%, var(--sky) 100%)"></div>
  <svg aria-hidden="true" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMax slice" style="position:absolute;inset:0;width:100%;height:100%;opacity:0.94;z-index:0;display:block;pointer-events:none">
    <defs>
      <radialGradient id="mistA" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="var(--mist)" stop-opacity="0.78"></stop>
        <stop offset="100%" stop-color="var(--mist)" stop-opacity="0"></stop>
      </radialGradient>
      <radialGradient id="mistB" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="var(--mist)" stop-opacity="0.78"></stop>
        <stop offset="100%" stop-color="var(--mist)" stop-opacity="0"></stop>
      </radialGradient>
      <linearGradient id="hillFar" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--m1)" stop-opacity="0.58"></stop>
        <stop offset="100%" stop-color="var(--paper)" stop-opacity="0"></stop>
      </linearGradient>
      <linearGradient id="hillMid" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--m2)" stop-opacity="0.58"></stop>
        <stop offset="100%" stop-color="var(--water)" stop-opacity="0.08"></stop>
      </linearGradient>
      <linearGradient id="hillNear" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--m3)" stop-opacity="0.62"></stop>
        <stop offset="100%" stop-color="var(--water)" stop-opacity="0.2"></stop>
      </linearGradient>
    </defs>
    <path d="M-60 630 C160 540,360 478,560 512 C780 548,980 454,1220 478 C1340 490,1425 516,1500 538 L1500 900 L-60 900 Z" fill="url(#hillFar)"></path>
    <path d="M-60 744 C180 698,380 650,580 614 C780 578,940 606,1140 572 C1290 548,1410 562,1500 584 L1500 900 L-60 900 Z" fill="url(#hillMid)"></path>
    <path d="M-60 784 C200 726,420 754,640 696 C860 638,1060 676,1300 636 C1385 622,1445 626,1500 640 L1500 900 L-60 900 Z" fill="url(#hillNear)"></path>
    <ellipse cx="460" cy="712" rx="540" ry="96" fill="url(#mistA)"></ellipse>
    <ellipse cx="1100" cy="656" rx="480" ry="82" fill="url(#mistB)"></ellipse>
  </svg>
  <svg aria-hidden="true" width="100%" height="100%" preserveAspectRatio="none" style="position: absolute; left: 0; top: 0; width: 100%; height: 100%; z-index: 0; display: block; pointer-events: none; mix-blend-mode: overlay; opacity: 0.1">
    <filter id="yql-grain" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="1" seed="3" stitchTiles="stitch"></feTurbulence>
      <feColorMatrix type="matrix" values="1 0 0 0 0  1 0 0 0 0  1 0 0 0 0  0 0 0 0 1"></feColorMatrix>
    </filter>
    <rect width="100%" height="100%" filter="url(#yql-grain)"></rect>
  </svg>
  <div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: repeating-linear-gradient(0deg, var(--weave) 0 1px, transparent 1px 3px), repeating-linear-gradient(90deg, var(--weave) 0 1px, transparent 1px 3px)"></div>`,
  "world": `<div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: linear-gradient(to top, var(--water) 0, var(--water) 306px, var(--paper) 378px, var(--sky) 900px)"></div>
  <svg aria-hidden="true" width="100%" height="100%" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMax slice" style="position: absolute; right: 0; bottom: 0; width: 100%; height: 100%; z-index: 0; display: block; overflow: visible; pointer-events: none; opacity: 1">
    <defs>
      <filter id="yqw-wet-near" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.018 0.05" numOctaves="3" seed="4" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="7" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="0.7"></feGaussianBlur>
      </filter>
      <filter id="yqw-wet-far" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.012 0.04" numOctaves="2" seed="11" result="n"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="9" xChannelSelector="R" yChannelSelector="G" result="d"></feDisplacementMap>
        <feGaussianBlur in="d" stdDeviation="2.2"></feGaussianBlur>
      </filter>
      <radialGradient id="yqw-mistg">
        <stop offset="0" style="stop-color: var(--mist); stop-opacity: 1"></stop>
        <stop offset="0.42" style="stop-color: var(--mist); stop-opacity: 0.72"></stop>
        <stop offset="0.75" style="stop-color: var(--mist); stop-opacity: 0.24"></stop>
        <stop offset="1" style="stop-color: var(--mist); stop-opacity: 0"></stop>
      </radialGradient>
      <linearGradient id="yqw-fade-hill" gradientUnits="userSpaceOnUse" x1="0" y1="600" x2="0" y2="880">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="0.5" stop-color="#fff" stop-opacity="0.6"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <linearGradient id="yqw-fade-far" gradientUnits="userSpaceOnUse" x1="0" y1="780" x2="0" y2="880">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <linearGradient id="yqw-crest-hill" gradientUnits="userSpaceOnUse" x1="0" y1="600" x2="0" y2="760">
        <stop offset="0" style="stop-color: var(--m4)"></stop>
        <stop offset="1" style="stop-color: var(--m2)"></stop>
      </linearGradient>
      <linearGradient id="yqw-fade-hill-x" gradientUnits="userSpaceOnUse" x1="1400" y1="0" x2="1428" y2="0">
        <stop offset="0" stop-color="#fff"></stop>
        <stop offset="0.5" stop-color="#fff" stop-opacity="0.4"></stop>
        <stop offset="1" stop-color="#fff" stop-opacity="0"></stop>
      </linearGradient>
      <mask id="yqw-mk-hill-x" maskUnits="userSpaceOnUse" x="0" y="0" width="1700" height="900"><rect x="0" y="0" width="1700" height="900" fill="url(#yqw-fade-hill-x)"></rect></mask>
      <mask id="yqw-mk-hill" maskUnits="userSpaceOnUse" x="0" y="0" width="1700" height="900"><rect x="0" y="0" width="1700" height="900" fill="url(#yqw-fade-hill)"></rect></mask>
      <mask id="yqw-mk-far" maskUnits="userSpaceOnUse" x="-400" y="0" width="2200" height="900"><rect x="-400" y="0" width="2200" height="900" fill="url(#yqw-fade-far)"></rect></mask>
    </defs>

    <g mask="url(#yqw-mk-far)">
      <path filter="url(#yqw-wet-far)" d="M-400 836 C -200 830, -40 822, 80 812 C 150 806, 190 794, 240 792 C 290 790, 320 806, 372 810 C 430 814, 470 800, 530 798 C 600 796, 660 812, 760 818 C 880 824, 980 816, 1060 812 C 1120 809, 1160 818, 1220 822 C 1320 828, 1500 832, 1800 836 L 1800 900 L -400 900 Z" style="fill: var(--m1)"></path>
    </g>

    <g mask="url(#yqw-mk-hill-x)">
    <g mask="url(#yqw-mk-hill)">
      <path filter="url(#yqw-wet-near)" d="M1540 900 L 1540 650 C 1500 646, 1470 640, 1440 632 C 1412 624, 1390 610, 1366 604 C 1346 599, 1330 606, 1314 618 C 1298 630, 1282 636, 1262 640 C 1240 644, 1222 652, 1204 666 C 1176 690, 1150 732, 1126 768 C 1110 790, 1090 806, 1064 818 C 1034 832, 1000 842, 950 852 L 950 900 Z" style="fill: url(#yqw-crest-hill)"></path>
    </g>
    </g>
    <g>
      <ellipse cx="1120" cy="830" rx="460" ry="40" style="fill: url(#yqw-mistg); opacity: 0.9"></ellipse>
      <ellipse cx="260" cy="846" rx="520" ry="36" style="fill: url(#yqw-mistg); opacity: 0.8"></ellipse>
    </g>
  </svg>

  <svg aria-hidden="true" width="100%" height="100%" preserveAspectRatio="none" style="position: absolute; left: 0; top: 0; width: 100%; height: 100%; z-index: 0; display: block; pointer-events: none; mix-blend-mode: overlay; opacity: 0.1">
    <filter id="yqw-grain" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="1" seed="3" stitchTiles="stitch"></feTurbulence>
      <feColorMatrix type="matrix" values="1 0 0 0 0  1 0 0 0 0  1 0 0 0 0  0 0 0 0 1"></feColorMatrix>
    </filter>
    <rect width="100%" height="100%" filter="url(#yqw-grain)"></rect>
  </svg>

  <div aria-hidden="true" style="position: absolute; left: 0; top: 0; right: 0; bottom: 0; z-index: 0; pointer-events: none; background-image: repeating-linear-gradient(0deg, var(--weave) 0 1px, transparent 1px 3px), repeating-linear-gradient(90deg, var(--weave) 0 1px, transparent 1px 3px)"></div>`
} as const;
export default function InkLandscape({variant="page"}: {variant?:"chat"|"chat-mobile"|"page"|"login"|"world"}) {
  if (variant === "chat") return <>
    <div aria-hidden="true" className="ink-landscape ink-landscape-chat"><div dangerouslySetInnerHTML={{__html:art.chat}} /></div>
    <div aria-hidden="true" className="ink-landscape ink-landscape-mobile"><div dangerouslySetInnerHTML={{__html:art.mobile}} /></div>
    <div aria-hidden="true" className="gallery-backdrop gallery-backdrop-chat" />
  </>;
  return <>
    <div aria-hidden="true" className="ink-landscape"><div dangerouslySetInnerHTML={{__html:art[variant === "chat-mobile" ? "mobile" : variant]}} /></div>
    <div aria-hidden="true" className={`gallery-backdrop ${variant === "chat-mobile" ? "gallery-backdrop-chat" : "gallery-backdrop-hero"}`} />
  </>;
}
