import React, { useState } from "react";
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  TransitionSeries,
  linearTiming,
  springTiming,
} from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { wipe } from "@remotion/transitions/wipe";
import { slide as slideTransition } from "@remotion/transitions/slide";
import {
  colors,
  fonts,
  darkBgStyle,
  dotGridStyle,
  Pill,
  HudFrame,
  AccentHeading,
} from "./theme";

export const SHORT_FPS = 30;
export const SHORT_WIDTH = 1080;
export const SHORT_HEIGHT = 1920;
export const SHORT_MAX_SEC = 30;
export const SHORT_TRANSITION_FRAMES = 12;

const PAD_X = 96;

/* ------------------------------------------------------------------ */
/* Duration helpers — UNCHANGED (API contract with n8n / server.js)    */
/* ------------------------------------------------------------------ */

function getTextLength(slide) {
  const heading = String(slide?.heading || "");
  const body = String(slide?.body || "");
  const chart = Array.isArray(slide?.chartData)
    ? slide.chartData.map((d) => `${d.label ?? ""}${d.value ?? ""}`).join(" ")
    : "";
  return heading.length + body.length + chart.length;
}

/** Frames for one scene; honors durationPerSlide override, else scales with text. */
export function getSceneDurationFrames(
  slide,
  fps = SHORT_FPS,
  durationPerSlide
) {
  if (Number(slide?.durationFrames) > 0) {
    return Math.max(SHORT_TRANSITION_FRAMES + 8, Math.round(Number(slide.durationFrames)));
  }
  if (durationPerSlide != null && Number(durationPerSlide) > 0) {
    return Math.max(
      SHORT_TRANSITION_FRAMES + 8,
      Math.round(Number(durationPerSlide))
    );
  }

  const len = getTextLength(slide);
  const type = slide?.type || "point";
  const charts = Array.isArray(slide?.chartData) ? slide.chartData : [];
  // Tighter pacing — long holds felt like dead air without VO.
  let seconds = 2.4 + Math.min(3.2, len / 55);

  if (type === "hook") {
    seconds = Math.max(2.6, Math.min(seconds, 4.2));
  } else if (type === "data" && charts.length > 0) {
    seconds = Math.max(3.2, Math.min(5.2, 2.8 + charts.length * 0.55));
  } else if (type === "cta") {
    seconds = Math.max(2.8, Math.min(seconds, 4.2));
  } else {
    seconds = Math.max(2.4, Math.min(seconds, 5.0));
  }

  return Math.round(seconds * fps);
}

export function getSceneDurations(
  slides,
  fps = SHORT_FPS,
  durationPerSlide,
  sceneAudio
) {
  const list =
    Array.isArray(slides) && slides.length > 0
      ? slides
      : [{ type: "hook", heading: " " }];

  const durations = list.map((s, i) => {
    const visual = getSceneDurationFrames(s, fps, durationPerSlide);
    const audioFrames = Number(sceneAudio?.[i]?.durationInFrames) || 0;
    return Math.max(visual, audioFrames);
  });

  return durations;
}

export function getShortDurationInFrames(
  slides,
  durationPerSlide,
  fps = SHORT_FPS,
  sceneAudio
) {
  const durations = getSceneDurations(
    slides,
    fps,
    durationPerSlide,
    sceneAudio
  );
  const n = durations.length;
  return Math.max(
    1,
    durations.reduce((a, b) => a + b, 0) -
      Math.max(0, n - 1) * SHORT_TRANSITION_FRAMES
  );
}

export function calculateRemotionShortMetadata({ props }) {
  return {
    durationInFrames: getShortDurationInFrames(
      props.slides,
      props.durationPerSlide,
      SHORT_FPS,
      props.sceneAudio
    ),
  };
}

function splitWords(text) {
  return String(text || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
}

/* ------------------------------------------------------------------ */
/* New dark design system ("Sudi Mampir" style)                        */
/* ------------------------------------------------------------------ */

/** Slow camera push — subtle drift keeps static scenes alive. */
function SceneCam({ children, punch = false }) {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: punch
      ? { damping: 11, stiffness: 160, mass: 0.55 }
      : { damping: 18, stiffness: 90, mass: 0.7 },
  });

  const enterScale = interpolate(enter, [0, 1], [punch ? 1.18 : 1.08, 1]);
  const drift = interpolate(frame, [0, Math.max(durationInFrames, 1)], [1, 1.045], {
    extrapolateRight: "clamp",
  });
  const scale = enterScale * drift;

  return (
    <AbsoluteFill style={{ ...darkBgStyle, overflow: "hidden" }}>
      <div style={dotGridStyle} />
      <AbsoluteFill
        style={{
          transform: `scale(${scale})`,
          transformOrigin: "50% 45%",
        }}
      >
        {children}
      </AbsoluteFill>
    </AbsoluteFill>
  );
}

/** Shared chrome: optional scene label and client handle; no template branding. */
const VChrome = ({ pill, handle }) => (
  <>
    <div style={{ position: "absolute", top: 88, left: 72, zIndex: 5 }}>
      {pill}
    </div>
    {handle ? (
      <div
        style={{
          position: "absolute",
          bottom: 84,
          left: 72,
          zIndex: 5,
          color: colors.ash,
          fontFamily: fonts.body,
          fontSize: 26,
          fontWeight: 600,
          letterSpacing: "0.18em",
        }}
      >
        {handle}
      </div>
    ) : null}
  </>
);

/** Hook — kinetic word slam, coral wash sweep, last word glows. */
export const ShortHook = ({ heading, handle, brandName }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const words = splitWords(heading);

  const sweep = interpolate(frame, [0, 28], [-40, 120], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <SceneCam punch>
      {/* sweeping coral wash */}
      <div
        style={{
          position: "absolute",
          left: `${sweep}%`,
          top: "22%",
          width: 420,
          height: 420,
          borderRadius: "50%",
          background:
            "radial-gradient(circle, rgba(255,107,74,0.30) 0%, transparent 70%)",
          filter: "blur(10px)",
          pointerEvents: "none",
        }}
      />

      <VChrome pill={<Pill>HOOK</Pill>} handle={handle} />

      <AbsoluteFill
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: `0 ${PAD_X}px`,
        }}
      >
        <h1
          style={{
            fontFamily: fonts.headline,
            fontSize: 148,
            lineHeight: 1.04,
            margin: 0,
            textTransform: "uppercase",
            letterSpacing: "0.01em",
            textAlign: "center",
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "center",
            gap: "0.08em 0.26em",
            maxWidth: 920,
          }}
        >
          {words.map((word, i) => {
            const isLast = i === words.length - 1;
            const delay = 4 + i * 3;
            const progress = spring({
              frame: frame - delay,
              fps,
              config: { damping: 11, stiffness: 170, mass: 0.45 },
            });
            const opacity = interpolate(progress, [0, 1], [0, 1]);
            const y = interpolate(progress, [0, 1], [70, 0]);
            const s = interpolate(progress, [0, 1], [1.35, 1]);
            const rot = interpolate(progress, [0, 1], [-4, 0]);

            return (
              <span
                key={`${i}-${word}`}
                style={{
                  display: "inline-block",
                  opacity,
                  transform: `translateY(${y}px) scale(${s}) rotate(${rot}deg)`,
                  transformOrigin: "center bottom",
                  color: isLast ? colors.accent : colors.paper,
                  textShadow: isLast
                    ? `0 0 30px ${colors.accentGlow}, 0 0 90px rgba(255,107,74,0.30)`
                    : undefined,
                }}
              >
                {word}
              </span>
            );
          })}
        </h1>
      </AbsoluteFill>
      {brandName ? <div style={{position:'absolute',bottom:335,left:90,right:90,textAlign:'center',fontFamily:fonts.body,fontSize:39,fontWeight:700,color:colors.accent,letterSpacing:'.06em'}}>{brandName}</div> : null}
    </SceneCam>
  );
};

/** Process visuals are animated UI metaphors, not static slides or fake screenshots. */
function ProcessVisual({ kind, frame, fps, mascotUrl, platforms = [], voicePulse = 0, body = '' }) {
  const enter = (delay) => spring({ frame: frame - delay, fps, config: { damping: 14, stiffness: 120 } });
  const card = (label, delay, extra = {}) => {
    const p = enter(delay);
    return <div style={{border:`2px solid ${colors.accent}`,borderRadius:28,padding:'28px 32px',background:'rgba(255,107,74,.12)',color:colors.paper,fontFamily:fonts.body,fontWeight:700,fontSize:34,opacity:p,transform:`translateY(${(1-p)*65}px) scale(${.88+p*.12})`,boxShadow:`0 12px 45px rgba(0,0,0,.26)`,...extra}}>{label}</div>;
  };
  if (kind === 'generic') {
    const words = String(body).replace(/[.!?]+$/,'').split(/\s+/).filter(Boolean);
    const size = Math.max(1, Math.ceil(words.length / 3));
    const labels = [0, 1, 2].map(i => words.slice(i * size, (i + 1) * size).join(' ')).filter(Boolean);
    return <div style={{position:'absolute',top:290,left:95,right:95,height:600,display:'flex',flexDirection:'column',justifyContent:'center',gap:22}}>
      {labels.map((label,i)=>card(label,5+i*9,{fontSize:38,minHeight:110,display:'flex',alignItems:'center',borderColor:colors.accent,background:colors.accentSoft}))}
      {publicImage(mascotUrl) ? <div style={{position:'absolute',right:0,top:-120,width:180,height:180,transform:`translateY(${Math.sin(frame/25)*7}px)`}}><SafeAssetImage url={mascotUrl} style={{width:'100%',height:'100%',objectFit:'contain'}}/></div> : null}
    </div>;
  }
  if (kind === 'content') {
    const items = [
      { title: 'IDE', detail: 'TOPIK', offset: 0 },
      { title: 'VISUAL', detail: 'GAMBAR', offset: 12 },
      { title: 'CAPTION', detail: 'TEKS', offset: 24 },
    ];
    const flow = (frame % 72) / 72;
    const flowX = 26 + flow * 48;
    return <div style={{position:'absolute',top:290,left:88,right:88,height:620,display:'flex',gap:20,alignItems:'center',justifyContent:'center'}}>
      <div style={{position:'absolute',left:120,right:120,top:272,height:3,background:'linear-gradient(90deg,transparent,rgba(255,107,74,.45),transparent)',opacity:.8}} />
      <div style={{position:'absolute',left:`${flowX}%`,top:256,width:28,height:28,borderRadius:'50%',background:colors.accent,boxShadow:`0 0 24px ${colors.accentGlow}`,transform:'translateX(-50%)',opacity:.9}} />
      {publicImage(mascotUrl) ? <div style={{position:'absolute',right:10,top:18,width:150,height:150,opacity:.86,transform:`translateY(${Math.sin(frame/18)*6}px) rotate(${Math.sin(frame/28)*1.5}deg)`,filter:`drop-shadow(0 10px 16px rgba(0,0,0,.35))`}}><SafeAssetImage url={mascotUrl} style={{width:'100%',height:'100%',objectFit:'contain'}} /></div> : null}
      {items.map((item,i)=>{
        const p = enter(4+item.offset);
        const bob = Math.sin(frame/24+i*1.8)*5;
        // A cosine cycle joins smoothly at its boundary; audio no longer jitters card geometry.
        const phase = ((frame - 12 - i * 24) % 96 + 96) % 96;
        const focus = (1 - Math.cos(2 * Math.PI * phase / 96)) / 2;
        const glow = `0 0 ${10 + focus * 35}px rgba(255,107,74,${0.16 + focus * 0.55})`;
        const border = `rgba(255,107,74,${0.25 + focus * 0.75})`;
        const cardBg = `linear-gradient(155deg,rgba(255,107,74,${0.06 + focus * 0.24}),rgba(255,107,74,.04))`;
        const progress = Math.min(1,Math.max(0,(frame-10-item.offset)/22));
        return <div key={item.title} style={{width:285,height:440,borderRadius:34,border:`2px solid ${border}`,background:cardBg,boxShadow:glow,padding:24,opacity:p,transform:`translateY(${(1-p)*110+bob}px) rotate(${(i-1)*3}deg)`,boxSizing:'border-box'}}>
          <div style={{fontFamily:fonts.body,fontSize:23,color:colors.accent,fontWeight:900,letterSpacing:3}}>{item.detail}</div>
          <div style={{marginTop:25,height:170,borderRadius:20,background:i===1?'radial-gradient(circle at 55% 40%,#ff997d 0 20%,#9b3e38 21% 40%,#242424 41%)':'linear-gradient(140deg,rgba(255,255,255,.14),rgba(255,107,74,.08))',position:'relative',overflow:'hidden'}}>
            <div style={{position:'absolute',left:20,right:20,bottom:20,height:8,borderRadius:8,background:focus?colors.accent:'rgba(255,255,255,.28)',transform:`scaleX(${progress})`,transformOrigin:'left'}}/>
          </div>
          <div style={{fontFamily:fonts.headline,fontSize:49,color:colors.paper,marginTop:24}}>{item.title}</div>
          <div style={{height:8,width:'85%',background:'rgba(255,255,255,.22)',borderRadius:8,marginTop:16}}/>
          <div style={{height:8,width:'60%',background:'rgba(255,255,255,.14)',borderRadius:8,marginTop:12}}/>
        </div>;
      })}
    </div>;
  }
  if (kind === 'profile') {
    const line = enter(15);
    return <div style={{position:'absolute',top:290,left:95,right:95,height:620}}>
      <div style={{position:'absolute',top:40,left:20,right:20,display:'flex',justifyContent:'space-between',alignItems:'center'}}>
        {card('PROFIL BISNIS',4,{width:305,textAlign:'center'})}
        <div style={{width:100,height:6,background:colors.accent,transform:`scaleX(${line})`,boxShadow:`0 0 24px ${colors.accentGlow}`}} />
        {card('IDE KONTEN',20,{width:305,textAlign:'center'})}
      </div>
      <div style={{position:'absolute',top:280,left:90,right:90,display:'flex',justifyContent:'space-between'}}>
        {['PRODUK','AUDIENS','GAYA'].map((name,i)=>card(name,8+i*6,{width:180,textAlign:'center',fontSize:26,borderColor:'rgba(255,255,255,.24)',background:'rgba(255,255,255,.06)'}))}
      </div>
      <div style={{position:'absolute',top:435,left:275,right:275,height:6,background:colors.accent,transform:`scaleX(${enter(28)})`,boxShadow:`0 0 24px ${colors.accentGlow}`}} />
      <div style={{position:'absolute',top:500,left:225,right:225}}>{card('SIAP DIREVIEW',35,{textAlign:'center',background:colors.accent,color:'#111'})}</div>
    </div>;
  }
  if (kind === 'review') {
    const send = enter(15);
    return <div style={{position:'absolute',top:220,left:170,right:170,height:720,border:'6px solid rgba(255,255,255,.36)',borderRadius:60,background:'linear-gradient(160deg,#252525,#111)',boxShadow:`0 20px 70px ${colors.accentGlow}`,transform:`translateY(${Math.sin(frame/22)*10-voicePulse*10}px)`}}>
      <div style={{width:140,height:18,borderRadius:20,background:'rgba(255,255,255,.24)',margin:'30px auto'}}/>
      <div style={{padding:'46px 50px',fontFamily:fonts.body,color:colors.paper}}>
        <div style={{fontSize:44,fontWeight:800,marginBottom:46}}>TELEGRAM <span style={{color:colors.accent}}>↗</span></div>
        {card('PAKET KONTEN SIAP',5,{fontSize:32,marginBottom:24})}
        {card('Gambar · Caption · Video',11,{fontSize:27,borderColor:'rgba(255,255,255,.23)',background:'rgba(255,255,255,.06)',marginBottom:34})}
        <div style={{display:'flex',gap:16,opacity:send,transform:`translateY(${(1-send)*50}px)`}}>
          <div style={{flex:1,borderRadius:24,padding:24,background:'#27b75a',textAlign:'center',fontSize:30,fontWeight:800}}>SETUJUI ✓</div>
          <div style={{flex:1,borderRadius:24,padding:24,background:'#683638',textAlign:'center',fontSize:30,fontWeight:800}}>REVISI ↻</div>
        </div>
      </div>
    </div>;
  }
  if (kind === 'price') {
    const p = enter(6);
    return <div style={{position:'absolute',top:320,left:120,right:120,height:500,borderRadius:42,border:`3px solid ${colors.accent}`,background:'linear-gradient(145deg,rgba(255,107,74,.22),rgba(255,107,74,.03))',boxShadow:`0 0 ${35+voicePulse*35}px ${colors.accentGlow}`,display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',opacity:p,transform:`scale(${.8+p*.2})`}}>
      <div style={{fontFamily:fonts.body,fontSize:34,fontWeight:800,color:colors.smoke,letterSpacing:4}}>SATU BISNIS · SATU PAKET</div>
      <div style={{fontFamily:fonts.headline,fontSize:130,color:colors.paper,lineHeight:1.25}}>Rp299rb</div>
      <div style={{fontFamily:fonts.body,fontSize:38,color:colors.accent,fontWeight:800}}>PER BULAN / BISNIS</div>
    </div>;
  }
  if (kind === 'platforms' && platforms.length) {
    return <div style={{position:'absolute',top:290,left:90,right:90,height:500,display:'grid',gridTemplateColumns:'1fr 1fr',gap:24,alignContent:'center'}}>{[...new Set(platforms)].slice(0,4).map((name,i)=><React.Fragment key={name}>{card(name,5+i*7,{textAlign:'center',padding:'55px 15px'})}</React.Fragment>)}</div>;
  }
  return <div style={{position:'absolute',top:330,left:155,right:155,height:470}}>
    <div style={{position:'absolute',top:80,left:65,right:65,display:'flex',flexDirection:'column',gap:22}}>{['Terlalu banyak tugas','Konten tertunda','Bisnis tetap berjalan'].map((s,i)=>card(s,4+i*8,{borderColor:i===2?colors.accent:'rgba(255,255,255,.2)',background:i===2?'rgba(255,107,74,.14)':'rgba(255,255,255,.05)'}))}</div>
  </div>;
}

/** Point — each step has its own moving visual metaphor. */
export const ShortPoint = ({ heading, body, slideNumber, handle, mascotUrl, visualKind = 'mascot', platforms = [], voiceEnvelope = [] }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const num = String(slideNumber ?? "").padStart(2, "0");

  const headingSpring = spring({
    frame: frame - 4,
    fps,
    config: { damping: 12, stiffness: 140, mass: 0.5 },
  });
  const headingY = interpolate(headingSpring, [0, 1], [52, 0]);
  const headingOpacity = interpolate(headingSpring, [0, 1], [0, 1]);

  const numSpring = spring({
    frame: frame - 2,
    fps,
    config: { damping: 10, stiffness: 120, mass: 0.55 },
  });
  const numScale = interpolate(numSpring, [0, 1], [0.4, 1]);
  const numOpacity = interpolate(numSpring, [0, 1], [0, 1]);
  const voicePulse = Number(voiceEnvelope[Math.floor(frame / 3)] || 0);
  const floatY = Math.sin(frame / 18 + Number(slideNumber || 0)) * 18 - voicePulse * 12;

  const bodyChunks = String(body || "")
    .split(/\n+/)
    .map((l) => l.trim())
    .filter(Boolean);
  const chunks =
    bodyChunks.length > 0
      ? bodyChunks
      : String(body || "")
          .split(/(?<=[.!?])\s+/)
          .map((l) => l.trim())
          .filter(Boolean);

  return (
    <SceneCam>
      <VChrome pill={<Pill>{num} POIN</Pill>} handle={handle} />

      {/* restrained numeral, behind the moving process visual */}
      <div
        style={{
          position: "absolute",
          top: 170,
          right: 30,
          fontFamily: fonts.headline,
          fontSize: 360,
          lineHeight: 1,
          color: "rgba(255,255,255,0.055)",
          letterSpacing: "-0.02em",
          opacity: numOpacity,
          transform: `scale(${numScale})`,
          transformOrigin: "right top",
          pointerEvents: "none",
          zIndex: 0,
        }}
      >
        {num}
      </div>

      <ProcessVisual kind={visualKind} frame={frame} fps={fps} mascotUrl={mascotUrl} platforms={platforms} voicePulse={voicePulse} body={body}/>

      <AbsoluteFill
        style={{
          display: "flex",
          flexDirection: "column",
          justifyContent: "flex-start",
          padding: `980px ${PAD_X}px 0`,
          zIndex: 1,
        }}
      >
        <div
          style={{
            opacity: headingOpacity,
            transform: `translateY(${headingY}px)`,
            marginBottom: 42,
          }}
        >
          <AccentHeading text={heading} fontSize={92} align="left" />
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
          {(chunks.length ? chunks : [""]).map((chunk, i) => {
            if (!chunk) return null;
            const delay = 8 + i * 4;
            const p = spring({
              frame: frame - delay,
              fps,
              config: { damping: 14, stiffness: 120, mass: 0.5 },
            });
            return (
              <p
                key={`b-${i}`}
                style={{
                  color: colors.smoke,
                  fontFamily: fonts.body,
                  fontSize: 38,
                  fontWeight: 400,
                  lineHeight: 1.5,
                  margin: 0,
                  maxWidth: 880,
                  opacity: p,
                  transform: `translateX(${interpolate(p, [0, 1], [44, 0])}px)`,
                }}
              >
                {chunk}
              </p>
            );
          })}
        </div>
      </AbsoluteFill>
    </SceneCam>
  );
};

const BAR_STAGGER = 5;

/** Data — bars with overshoot settle; highest bar glows coral. */
export const ShortData = ({
  heading,
  body = "",
  chartData = [],
  slideNumber,
  handle,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const num = String(slideNumber ?? "").padStart(2, "0");
  const maxValue = Math.max(...chartData.map((d) => d.value), 1);
  const bodyLine = String(body || "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)[0];

  const titleSpring = spring({
    frame: frame - 2,
    fps,
    config: { damping: 12, stiffness: 130 },
  });
  const bodyOpacity = interpolate(frame, [8, 16], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <SceneCam>
      <VChrome pill={<Pill>{num} DATA</Pill>} handle={handle} />

      <AbsoluteFill
        style={{
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          padding: `0 ${PAD_X}px`,
        }}
      >
        <div
          style={{
            opacity: titleSpring,
            transform: `translateY(${interpolate(titleSpring, [0, 1], [40, 0])}px)`,
            marginBottom: bodyLine ? 28 : 64,
          }}
        >
          <AccentHeading text={heading} fontSize={88} align="left" />
        </div>

        {bodyLine ? (
          <p
            style={{
              color: colors.smoke,
              fontFamily: fonts.body,
              fontSize: 34,
              lineHeight: 1.4,
              margin: "0 0 64px 0",
              opacity: bodyOpacity,
              maxWidth: 900,
            }}
          >
            {bodyLine.length > 140 ? `${bodyLine.slice(0, 137)}…` : bodyLine}
          </p>
        ) : null}

        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 48,
          }}
        >
          {chartData.map((item, index) => {
            const barStart = 10 + index * BAR_STAGGER;
            const widthPct = (item.value / maxValue) * 100;
            const isHighest = item.value === maxValue;

            // overshoot past target then settle via spring
            const barSpring = spring({
              frame: frame - barStart,
              fps,
              config: { damping: 9, stiffness: 95, mass: 0.55 },
            });
            const overshoot = interpolate(barSpring, [0, 0.7, 1], [0, 1.12, 1]);
            const barWidth = Math.min(100, widthPct * overshoot);

            const labelOpacity = interpolate(frame - barStart, [0, 10], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            });

            const valuePop = spring({
              frame: frame - barStart - 6,
              fps,
              config: { damping: 11, stiffness: 160 },
            });

            return (
              <div
                key={`${item.label}-${index}`}
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: 16,
                  opacity: labelOpacity,
                  transform: `translateX(${interpolate(labelOpacity, [0, 1], [30, 0])}px)`,
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "baseline",
                    gap: 16,
                  }}
                >
                  <div
                    style={{
                      color: colors.paper,
                      fontFamily: fonts.body,
                      fontSize: 34,
                      fontWeight: 600,
                      lineHeight: 1.25,
                      flex: 1,
                    }}
                  >
                    {item.label}
                  </div>
                  <div
                    style={{
                      color: isHighest ? colors.accent : colors.paper,
                      fontFamily: fonts.headline,
                      fontSize: 52,
                      flexShrink: 0,
                      transform: `scale(${interpolate(valuePop, [0, 1], [0.6, 1])})`,
                      textShadow: isHighest
                        ? `0 0 24px ${colors.accentGlow}`
                        : undefined,
                    }}
                  >
                    {item.value}%
                  </div>
                </div>

                <div
                  style={{
                    height: 44,
                    backgroundColor: colors.track,
                    borderRadius: 22,
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      width: `${barWidth}%`,
                      height: "100%",
                      background: isHighest
                        ? `linear-gradient(90deg, ${colors.accentDeep}, ${colors.accent})`
                        : "rgba(255,255,255,0.72)",
                      borderRadius: 22,
                      boxShadow: isHighest
                        ? `0 0 28px ${colors.accentGlow}`
                        : undefined,
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </SceneCam>
  );
};

/** CTA — punch scale + glowing coral pill button. */
export const ShortCTA = ({ heading, body, handle, logoUrl }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const scale = spring({
    frame,
    fps,
    config: { damping: 10, stiffness: 130, mass: 0.55 },
    from: 0.78,
    to: 1,
  });

  const opacity = interpolate(frame, [0, 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const pulse = interpolate(
    Math.sin((frame / fps) * Math.PI * 2.2),
    [-1, 1],
    [0.94, 1.06]
  );

  const bodyLines = String(body || "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

  return (
    <SceneCam punch>
      <VChrome pill={<Pill>COBA DEMO</Pill>} handle={handle} />

      <AbsoluteFill
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: `0 ${PAD_X}px`,
        }}
      >
        <div
          style={{
            opacity,
            transform: `scale(${scale})`,
            textAlign: "center",
            width: "100%",
          }}
        >
          {logoUrl ? <SafeAssetImage url={logoUrl} style={{width:220,height:220,objectFit:'contain',margin:'0 auto 28px'}} /> : null}
          <div style={{ marginBottom: 48 }}>
            <AccentHeading
              text={heading || "Siap naik level?"}
              fontSize={118}
              align="center"
            />
          </div>

          {bodyLines.length > 0 ? (
            <div
              style={{ display: "flex", flexDirection: "column", gap: 18 }}
            >
              {bodyLines.map((line, i) => {
                const isUrl =
                  /rachel\.pethalvoid\.com|kurasi\.pethalvoid\.com/i.test(line) ||
                  /^https?:\/\//i.test(line);
                return (
                  <p
                    key={`${i}-${line.slice(0, 24)}`}
                    style={{
                      color: isUrl ? colors.accent : colors.smoke,
                      fontFamily: fonts.body,
                      fontSize: isUrl ? 38 : 34,
                      fontWeight: isUrl ? 700 : 400,
                      lineHeight: 1.45,
                      margin: 0,
                      wordBreak: "break-word",
                      textShadow: isUrl
                        ? `0 0 18px ${colors.accentGlow}`
                        : undefined,
                    }}
                  >
                    {line}
                  </p>
                );
              })}
            </div>
          ) : null}

          {handle ? (
            <div
              style={{
                marginTop: 76,
                display: "flex",
                justifyContent: "center",
              }}
            >
              <div
                style={{
                  backgroundColor: colors.accent,
                  borderRadius: 999,
                  padding: "30px 72px",
                  fontFamily: fonts.body,
                  fontSize: 40,
                  fontWeight: 700,
                  color: "#141414",
                  letterSpacing: "0.03em",
                  boxShadow: `0 0 44px ${colors.accentGlow}`,
                  transform: `scale(${pulse})`,
                }}
              >
                {handle}
              </div>
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    </SceneCam>
  );
};

/* ------------------------------------------------------------------ */
/* Scene router + main composition — UNCHANGED (API contract)          */
/* ------------------------------------------------------------------ */

const publicImage = (url) => typeof url === "string" && /^https:\/\/[^\s/]+\//i.test(url) ? url : "";

function SafeAssetImage({ url, style }) {
  const [failed, setFailed] = useState(false);
  const src = publicImage(url);
  if (!src || failed) return null;
  // Assets are HTTPS-public because Lambda cannot read VPS files or localhost.
  return <img src={src} alt="" onError={() => setFailed(true)} style={style} />;
}

function FootageScene({ heading, clipUrl, handle, brandName, voiceEnvelope = [] }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rise = spring({ frame, fps, config: { damping: 16, stiffness: 110 } });
  const voicePulse = Number(voiceEnvelope[Math.floor(frame / 3)] || 0);
  return <AbsoluteFill style={{background: colors.bgDeep}}>
    <OffthreadVideo src={clipUrl} muted style={{width:'100%',height:'100%',objectFit:'cover',transform:`scale(${1+voicePulse*.018})`}} />
    <AbsoluteFill style={{background:'linear-gradient(180deg,rgba(0,0,0,.25),rgba(0,0,0,.05) 38%,rgba(0,0,0,.78))'}} />
    <VChrome pill={<Pill>{brandName || 'BRAND'}</Pill>} handle={handle} />
    <div style={{position:'absolute',left:78,right:78,bottom:390,transform:`translateY(${(1-rise)*100}px)`,opacity:rise}}>
      <AccentHeading text={heading} fontSize={110} align="left" />
    </div>
  </AbsoluteFill>;
}

function MascotScene({ heading, body, handle, mascotUrl, brandName }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const scale = spring({ frame, fps, config: { damping: 13, stiffness: 115 } });
  return <SceneCam punch><VChrome pill={<Pill>KENALI {brandName || 'KAMI'}</Pill>} handle={handle}/>
    <AbsoluteFill style={{top:250,bottom:250,left:72,right:72,display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',gap:42}}>
      <SafeAssetImage url={mascotUrl} style={{height:670,width:820,objectFit:'contain',transform:`translateY(${Math.sin(frame/24)*12}px) rotate(${Math.sin(frame/42)*1.2}deg) scale(${scale * (1 + Math.sin(frame/36)*.016)})`}} />
      <AccentHeading text={heading} fontSize={106} align="center" />
      {body ? <div style={{fontFamily:fonts.body,fontSize:38,color:colors.smoke,textAlign:'center'}}>{body}</div>:null}
    </AbsoluteFill></SceneCam>;
}

function ProductScene({ heading, body, product, handle, brandName }) {
  const frame = useCurrentFrame();
  return <SceneCam><VChrome pill={<Pill>PRODUK</Pill>} handle={handle}/>
    <AbsoluteFill style={{top:250,bottom:250,left:72,right:72,display:'flex',flexDirection:'column',alignItems:'center',justifyContent:'center',gap:18}}>
      <div style={{width:780,height:620,borderRadius:36,overflow:'hidden',background:colors.track,boxShadow:`0 0 65px ${colors.accentGlow}`}}>
        <SafeAssetImage url={product?.url} style={{width:'100%',height:'100%',objectFit:'cover',transform:`translateX(${Math.sin(frame/32)*12}px) scale(${1.04+frame*.00025})`}}/>
      </div>
      <div style={{fontFamily:fonts.headline,fontSize:72,color:colors.paper,textAlign:'center',lineHeight:1.02}}>{product?.caption || heading || brandName}</div>
      {product?.price ? <div style={{fontFamily:fonts.headline,fontSize:55,color:colors.accent}}>{product.price}</div>:null}
      {body ? <div style={{fontFamily:fonts.body,fontSize:32,color:colors.smoke,textAlign:'center'}}>{body}</div>:null}
      <Pill>{brandName || handle}</Pill>
    </AbsoluteFill></SceneCam>;
}

/** Any owner-named visual can become a scene; no mascot/product taxonomy. */
function NamedAssetScene({ heading, body, asset, variant = 'frame', handle, brandName }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({frame, fps, config:{damping:17,stiffness:105}});
  const drift = 1.015 + Math.min(frame, 160) * .00027;
  const photo = (style) => <SafeAssetImage url={asset?.url} style={{width:'100%',height:'100%',objectFit:'contain',transform:`scale(${drift})`,...style}}/>;
  const title = <><AccentHeading text={heading} fontSize={variant==='split'?108:96} align="left" />
    {body ? <div style={{fontFamily:fonts.body,fontSize:37,lineHeight:1.28,color:colors.smoke,marginTop:30}}>{body}</div>:null}</>;
  if (variant === 'poster') return <AbsoluteFill style={{background:colors.bgDeep,overflow:'hidden'}}>
    <AbsoluteFill style={{opacity:.38,filter:'blur(42px) brightness(.5)',transform:'scale(1.25)'}}>{photo({objectFit:'cover'})}</AbsoluteFill>
    <div style={{position:'absolute',top:210,left:42,right:42,height:1020,transform:`translateY(${(1-enter)*80}px)`,opacity:enter}}>{photo({})}</div>
    <div style={{position:'absolute',left:0,right:0,bottom:0,height:700,background:'linear-gradient(transparent,rgba(0,0,0,.94) 26%)'}}/>
    <VChrome pill={<Pill>{brandName || 'VISUAL'}</Pill>} handle={handle}/>
    <div style={{position:'absolute',left:78,right:78,bottom:240,opacity:enter,transform:`translateY(${(1-enter)*65}px)`}}>{title}</div>
  </AbsoluteFill>;
  if (variant === 'split') return <AbsoluteFill style={{background:colors.bgDeep}}>
    <div style={{position:'absolute',top:165,left:52,right:52,height:915,borderRadius:44,overflow:'hidden',background:'rgba(255,255,255,.07)',transform:`translateX(${(1-enter)*95}px)`}}>{photo({})}</div>
    <VChrome pill={<Pill>{brandName || 'VISUAL'}</Pill>} handle={handle}/>
    <div style={{position:'absolute',left:80,right:80,top:1150,opacity:enter,transform:`translateY(${(1-enter)*70}px)`}}>{title}</div>
  </AbsoluteFill>;
  if (variant === 'spotlight') return <SceneCam>
    <VChrome pill={<Pill>{brandName || 'VISUAL'}</Pill>} handle={handle}/>
    <div style={{position:'absolute',top:245,left:110,right:110,height:770,borderRadius:'50%',overflow:'hidden',background:'rgba(255,255,255,.06)',boxShadow:`0 0 110px ${colors.accentGlow}`,transform:`scale(${.86+enter*.14})`}}>{photo({})}</div>
    <div style={{position:'absolute',left:88,right:88,top:1125,opacity:enter}}>{title}</div>
  </SceneCam>;
  return <SceneCam>
    <VChrome pill={<Pill>{brandName || 'VISUAL'}</Pill>} handle={handle}/>
    <div style={{position:'absolute',top:240,left:115,right:115,height:770,borderRadius:34,border:'2px solid rgba(255,255,255,.28)',background:'rgba(255,255,255,.07)',padding:28,transform:`rotate(${(1-enter)*-4}deg) scale(${.9+enter*.1})`}}>{photo({})}</div>
    <div style={{position:'absolute',left:88,right:88,top:1130,opacity:enter}}>{title}</div>
  </SceneCam>;
}

function ShortScene({ slide, handle, assets, brandName, voiceEnvelope = [] }) {
  const type = slide?.type || "point";
  const slideNumber = slide?.slideNumber;
  const chartData = Array.isArray(slide?.chartData)
    ? slide.chartData.filter(
        (d) => d && String(d.label || "").trim() && Number.isFinite(Number(d.value))
      )
    : [];
  const common = {
    heading: slide?.heading || "",
    body: slide?.body || "",
    handle: handle || "",
    slideNumber,
  };

  switch (type) {
    case "asset":
      return publicImage(slide?.asset?.url) ? <NamedAssetScene heading={common.heading} body={common.body} asset={slide.asset} variant={slide?.layoutVariant} handle={handle} brandName={brandName}/> : <ShortPoint {...common}/>;
    case "footage":
      return publicImage(assets?.clipUrl) ? <FootageScene heading={common.heading} clipUrl={assets.clipUrl} handle={handle} brandName={brandName} voiceEnvelope={voiceEnvelope}/> : <ShortPoint {...common}/>;
    case "mascot":
      return publicImage(assets?.mascotUrl) ? <MascotScene heading={common.heading} body={common.body} handle={handle} mascotUrl={assets.mascotUrl} brandName={brandName}/> : <ShortHook heading={common.heading} handle={common.handle} brandName={brandName}/>;
    case "product": {
      const p = slide?.product || assets?.productPhotos?.[0];
      return publicImage(p?.url) ? <ProductScene heading={common.heading} body={common.body} product={p} handle={handle} brandName={brandName}/> : <ShortPoint {...common}/>;
    }
    case "hook":
      return slide?.hookStyle==='text' ? <ShortHook heading={common.heading} handle={common.handle} brandName={brandName}/> : slide?.hookStyle==='asset'&&publicImage(slide?.heroAsset?.url) ? <NamedAssetScene heading={common.heading} body={common.body} asset={slide.heroAsset} variant="poster" handle={handle} brandName={brandName}/> : publicImage(assets?.clipUrl) ? <FootageScene heading={common.heading} clipUrl={assets.clipUrl} handle={handle} brandName={brandName} voiceEnvelope={voiceEnvelope}/> : publicImage(assets?.mascotUrl) ? <MascotScene heading={common.heading} body={common.body} handle={handle} mascotUrl={assets.mascotUrl} brandName={brandName}/> : <ShortHook heading={common.heading} handle={common.handle} brandName={brandName}/>;
    case "data":
      // Empty chartData used to render a blank paper scene — fall back to point.
      if (chartData.length === 0) {
        return (
          <ShortPoint
            heading={common.heading}
            body={common.body}
            slideNumber={slideNumber}
            handle={common.handle}
          />
        );
      }
      return (
        <ShortData
          heading={common.heading}
          body={common.body}
          chartData={chartData}
          slideNumber={slideNumber}
          handle={common.handle}
        />
      );
    case "cta":
      return (
        <ShortCTA
          heading={common.heading}
          body={common.body}
          handle={common.handle}
          logoUrl={assets?.logoUrl}
        />
      );
    case "point":
    case "takeaway":
    default:
      return (
        <ShortPoint
          heading={common.heading}
          body={common.body}
          slideNumber={slideNumber}
          handle={common.handle}
          mascotUrl={assets?.mascotUrl}
          visualKind={slide?.visualKind}
          platforms={slide?.platforms}
          voiceEnvelope={voiceEnvelope}
        />
      );
  }
}

const WIPE_DIRS = ["from-left", "from-bottom", "from-right", "from-top"];
const SLIDE_DIRS = ["from-left", "from-bottom", "from-right", "from-top"];

/**
 * Product short path — 1080×1920 motion-graphics reel.
 * Optional VO per scene; soft BGM bed by default so reels aren't silent.
 */
export const RemotionShort = ({
  slides = [],
  handle = "",
  durationPerSlide,
  sceneAudio,
  voiceEnvelopes = [],
  bgm = true,
  assets,
  captions = [],
  brandName = "",
  accentColor = "#ff6b4a",
  backgroundColor = "#161616",
  styleSeed = 0,
}) => {
  const { fps } = useVideoConfig();
  const list =
    Array.isArray(slides) && slides.length > 0
      ? slides
      : [
          {
            type: "hook",
            slideNumber: 1,
            heading: "Your hook goes here",
          },
        ];

  const durations = getSceneDurations(
    list,
    fps,
    durationPerSlide,
    sceneAudio
  );

  const hasVo = Array.isArray(sceneAudio) && sceneAudio.some((a) => a?.src);
  const bgmVolume = hasVo ? 0.18 : 0.45;

  return (
    <AbsoluteFill style={{ backgroundColor: colors.bgDeep, '--rachel-accent': /^#[0-9a-fA-F]{6}$/.test(accentColor) ? accentColor : '#ff6b4a', '--brand-bg': /^#[0-9a-fA-F]{6}$/.test(backgroundColor) ? backgroundColor : '#161616' }}>
      {bgm !== false ? (
        <Audio
          src={staticFile("bgm-default.mp3")}
          volume={bgmVolume}
          loop
        />
      ) : null}
      <TransitionSeries>
        {list.flatMap((slide, index) => {
          const audio = sceneAudio?.[index];
          const seq = (
            <TransitionSeries.Sequence
              key={`seq-${slide.type}-${slide.slideNumber ?? index}`}
              durationInFrames={durations[index]}
              name={`short-${slide.slideNumber ?? index + 1}`}
            >
              {audio?.src ? <Audio src={audio.src} /> : null}
              <ShortScene slide={slide} handle={handle} assets={assets} brandName={brandName} voiceEnvelope={voiceEnvelopes?.[index]} />
            </TransitionSeries.Sequence>
          );

          if (index >= list.length - 1) {
            return [seq];
          }

          const mode = (index + styleSeed) % 3;
          let presentation;
          if (mode === 0) {
            presentation = wipe({
              direction: WIPE_DIRS[(index + styleSeed) % WIPE_DIRS.length],
            });
          } else if (mode === 1) {
            presentation = slideTransition({
              direction: SLIDE_DIRS[(index + styleSeed) % SLIDE_DIRS.length],
            });
          } else {
            presentation = fade();
          }

          const transition = (
            <TransitionSeries.Transition
              key={`tr-${index}`}
              presentation={presentation}
              timing={
                mode === 2
                  ? linearTiming({
                      durationInFrames: SHORT_TRANSITION_FRAMES,
                    })
                  : springTiming({
                      config: { damping: 16, stiffness: 100 },
                      durationInFrames: SHORT_TRANSITION_FRAMES,
                    })
              }
            />
          );

          return [seq, transition];
        })}
      </TransitionSeries>
      {Array.isArray(captions) ? <div style={{position:'absolute',top:1390,left:88,right:88,zIndex:20,textAlign:'center'}}>{captions.map((cap,i)=><CaptionCue key={i} cue={cap}/>)}</div> : null}
    </AbsoluteFill>
  );
};

function CaptionCue({ cue }) {
  const frame = useCurrentFrame();
  if (!cue || frame < Number(cue.startFrame) || frame >= Number(cue.endFrame)) return null;
  return <span style={{display:'inline-block',background:'rgba(12,12,12,.82)',borderRadius:18,padding:'14px 25px',fontFamily:fonts.body,fontWeight:700,fontSize:40,color:colors.paper,maxWidth:'100%'}}>{String(cue.text || '').slice(0,150)}</span>;
}
