import React from "react";
import { Composition } from "remotion";
import { Motion, type MotionProps } from "./Motion";

const EMPTY: MotionProps = {
  plan: {
    version: 1,
    width: 1080,
    height: 1920,
    fps: 30,
    duration: 3,
    font: "Montserrat",
    brand: { accent: "#4C7DFF", text: "#F4F5F7", background: "#1B1C1E", dark: "#111111" },
    safe: { top: 160, bottom: 480, left: 60, right: 150 },
    captions: null,
    hook: null,
    endcard: null,
    transitions: null,
  },
};

export const RemotionRoot: React.FC = () => (
  <Composition
    id="Motion"
    component={Motion}
    defaultProps={EMPTY}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={90}
    calculateMetadata={({ props }) => ({
      fps: props.plan.fps,
      width: props.plan.width,
      height: props.plan.height,
      durationInFrames: Math.max(1, Math.round(props.plan.duration * props.plan.fps)),
    })}
  />
);
