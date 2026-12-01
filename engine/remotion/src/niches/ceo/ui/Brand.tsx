/**
 * Channel branding on top of everything: "@outrichguy" in the top-right corner of every frame, and the outro card for
 * the last ~4 s: the skit's comment question (speech bubble, top of the safe zone), then a big pulsing FOLLOW button with
 * the handle as the main focus and "Dio's Stories" smaller underneath (lower third), the CEO's face clear between them.
 */
import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import type { ReelSpec } from "../../../core/types";
import { FONTS } from "./fonts";

const clamp01 = (x: number) => Math.max(0, Math.min(1, x));
const backOut = (x: number) => { const c = 1.7; const t = clamp01(x) - 1; return 1 + (c + 1) * t * t * t + c * t * t; };

export const BrandLayer: React.FC<{ reel: ReelSpec }> = ({ reel }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const b = reel.meta.brand;
  if (!b) return null;
  const t = frame / fps;
  const o = b.outro;
  const k = o ? t - o.start : -1;
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {b.corner && !(o && k >= 0) && (
        <div style={{ position: "absolute", top: 296, right: 110, padding: "8px 26px", borderRadius: 40, background: "rgba(0,0,0,0.5)",
                      color: "#fff", fontFamily: FONTS.caption, fontSize: 40, letterSpacing: 1 }}>{b.corner}</div>
      )}
      {o && k >= 0 && (
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "flex-start", paddingTop: o.question ? 296 : 300 }}>
          <div style={{ position: "absolute", inset: 0, background: "linear-gradient(rgba(0,0,0,0.45), rgba(0,0,0,0) 30%, rgba(0,0,0,0) 55%, rgba(0,0,0,0.55))", opacity: clamp01(k / 0.25) }} />
          {o.question && (
            /* the skit's comment question: a speech bubble from the CEO, inside the 9:16 safe zone */
            <div style={{ position: "relative", maxWidth: 800, marginBottom: 56, padding: "18px 40px", background: "#fff", color: "#111",
                          border: "6px solid #111", borderRadius: 34, boxShadow: "0 8px 0 #111", textAlign: "center",
                          fontFamily: FONTS.caption, fontSize: o.question.length > 30 ? 60 : 72, lineHeight: 1.08,
                          transform: `scale(${backOut(k / 0.3)})`, opacity: clamp01(k / 0.12) }}>
              {o.question}
              <div style={{ position: "absolute", left: "50%", bottom: -34, marginLeft: -26, width: 0, height: 0,
                            borderLeft: "26px solid transparent", borderRight: "26px solid transparent", borderTop: "34px solid #111" }} />
            </div>
          )}
          {/* FOLLOW card in the lower third (floor area), so the CEO's face between the two stays visible */}
          <div style={{ position: "absolute", top: 1160, left: 0, right: 0, display: "flex", flexDirection: "column", alignItems: "center" }}>
            <div style={{ transform: `scale(${backOut((k - (o.question ? 0.25 : 0)) / 0.35)}) scale(${1 + 0.04 * Math.sin(k * 9) * (k > 0.6 ? 1 : 0)})`, background: "#E8312F",
                          color: "#fff", fontFamily: FONTS.caption, fontSize: 96, padding: "10px 64px", borderRadius: 70, border: "6px solid #111",
                          boxShadow: "0 10px 0 #111" }}>FOLLOW</div>
            <div style={{ marginTop: 34, transform: `translateY(${(1 - backOut((k - 0.15) / 0.35)) * 60}px)`, opacity: clamp01((k - 0.15) / 0.2),
                          color: "#FFE14D", fontFamily: FONTS.caption, fontSize: 132, lineHeight: 1, WebkitTextStroke: "6px #111",
                          paintOrder: "stroke", textShadow: "0 8px 0 #111" }}>{o.headline}</div>
            <div style={{ marginTop: 22, opacity: clamp01((k - 0.45) / 0.25), color: "#fff", fontFamily: FONTS.ui, fontWeight: 800,
                          fontSize: 46, letterSpacing: 2, textShadow: "0 3px 0 #111" }}>{o.sub}</div>
          </div>
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};
