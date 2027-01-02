"use client";
import type { Provider } from "../../api/catalog";
import Image, { type StaticImageData } from "next/image";
import { Building2 } from "lucide-react";
import { useState } from "react";
import ai302 from "@lobehub/icons-static-svg/icons/ai302-color.svg";
import aihubmix from "@lobehub/icons-static-svg/icons/aihubmix-color.svg";
import alibaba from "@lobehub/icons-static-svg/icons/alibaba-color.svg";
import arcee from "@lobehub/icons-static-svg/icons/arcee-color.svg";
import aws from "@lobehub/icons-static-svg/icons/aws-color.svg";
import azure from "@lobehub/icons-static-svg/icons/azure-color.svg";
import bedrock from "@lobehub/icons-static-svg/icons/bedrock-color.svg";
import cerebras from "@lobehub/icons-static-svg/icons/cerebras-color.svg";
import cloudflare from "@lobehub/icons-static-svg/icons/cloudflare-color.svg";
import codex from "@lobehub/icons-static-svg/icons/codex-color.svg";
import cohere from "@lobehub/icons-static-svg/icons/cohere-color.svg";
import copilot from "@lobehub/icons-static-svg/icons/copilot-color.svg";
import crusoe from "@lobehub/icons-static-svg/icons/crusoe-color.svg";
import deepinfra from "@lobehub/icons-static-svg/icons/deepinfra-color.svg";
import deepseek from "@lobehub/icons-static-svg/icons/deepseek-color.svg";
import dothoosh from "@lobehub/icons-static-svg/icons/dothoosh-color.svg";
import empiriolabs from "@lobehub/icons-static-svg/icons/empiriolabs-color.svg";
import fireworks from "@lobehub/icons-static-svg/icons/fireworks-color.svg";
import google from "@lobehub/icons-static-svg/icons/google-color.svg";
import greenpt from "@lobehub/icons-static-svg/icons/greenpt-color.svg";
import huggingface from "@lobehub/icons-static-svg/icons/huggingface-color.svg";
import inceptron from "@lobehub/icons-static-svg/icons/inceptron-color.svg";
import longcat from "@lobehub/icons-static-svg/icons/longcat-color.svg";
import meta from "@lobehub/icons-static-svg/icons/meta-color.svg";
import minimax from "@lobehub/icons-static-svg/icons/minimax-color.svg";
import mistral from "@lobehub/icons-static-svg/icons/mistral-color.svg";
import modelscope from "@lobehub/icons-static-svg/icons/modelscope-color.svg";
import morph from "@lobehub/icons-static-svg/icons/morph-color.svg";
import nova from "@lobehub/icons-static-svg/icons/nova-color.svg";
import nvidia from "@lobehub/icons-static-svg/icons/nvidia-color.svg";
import openrouter from "@lobehub/icons-static-svg/icons/openrouter-color.svg";
import perplexity from "@lobehub/icons-static-svg/icons/perplexity-color.svg";
import phala from "@lobehub/icons-static-svg/icons/phala-color.svg";
import poe from "@lobehub/icons-static-svg/icons/poe-color.svg";
import poolside from "@lobehub/icons-static-svg/icons/poolside-color.svg";
import reflection from "@lobehub/icons-static-svg/icons/reflection-color.svg";
import sakana from "@lobehub/icons-static-svg/icons/sakana-color.svg";
import sambanova from "@lobehub/icons-static-svg/icons/sambanova-color.svg";
import sensenova from "@lobehub/icons-static-svg/icons/sensenova-color.svg";
import siliconcloud from "@lobehub/icons-static-svg/icons/siliconcloud-color.svg";
import stepfun from "@lobehub/icons-static-svg/icons/stepfun-color.svg";
import submodel from "@lobehub/icons-static-svg/icons/submodel-color.svg";
import together from "@lobehub/icons-static-svg/icons/together-color.svg";
import upstage from "@lobehub/icons-static-svg/icons/upstage-color.svg";
import venice from "@lobehub/icons-static-svg/icons/venice-color.svg";
import vertexai from "@lobehub/icons-static-svg/icons/vertexai-color.svg";
import volcengine from "@lobehub/icons-static-svg/icons/volcengine-color.svg";
import voyage from "@lobehub/icons-static-svg/icons/voyage-color.svg";
import wandb from "@lobehub/icons-static-svg/icons/wandb-color.svg";
import workersai from "@lobehub/icons-static-svg/icons/workersai-color.svg";
import zhipu from "@lobehub/icons-static-svg/icons/zhipu-color.svg";

const colored: Record<string, StaticImageData> = {
  "302ai": ai302,
  aihubmix,
  alibaba,
  "alibaba-cn": alibaba,
  "alibaba-coding-plan": alibaba,
  "alibaba-coding-plan-cn": alibaba,
  "alibaba-token-plan-cn": alibaba,
  "amazon-bedrock": bedrock,
  "amazon-polly": aws,
  arcee,
  azure,
  cerebras,
  "cloudflare-ai-gateway": cloudflare,
  "cloudflare-workers-ai": workersai,
  cohere,
  crusoe,
  deepinfra,
  deepseek,
  dothoosh,
  empiriolabs,
  fireworks,
  gemini: google,
  "github-copilot": copilot,
  google,
  "google-ai-plan": google,
  "google-vertex": vertexai,
  greenpt,
  huggingface,
  inceptron,
  longcat,
  meta,
  minimax,
  "minimax-cn": minimax,
  "minimax-cn-coding-plan": minimax,
  "minimax-coding-plan": minimax,
  mistral,
  modelscope,
  morph,
  nova,
  nvidia,
  "openai-codex": codex,
  openrouter,
  perplexity,
  "perplexity-orchestrator": perplexity,
  phala,
  poe,
  poolside,
  reflection,
  sakana,
  sambanova,
  sensenova,
  siliconflow: siliconcloud,
  "siliconflow-cn": siliconcloud,
  stepfun,
  submodel,
  together,
  upstage,
  venice,
  volcengine,
  voyage,
  wandb,
  zhipuai: zhipu,
  "zhipuai-coding-plan": zhipu,
};

// Models.dev supplies monochrome marks. Tint the original artwork consistently across views.
const tones: Record<string, number> = {
  openai: 123,
  "openai-chatgpt": 123,
  anthropic: 356,
  groq: 351,
  xai: 207,
  typesafe: 185,
};
const palette = [115, 143, 163, 181, 196, 222, 255, 303, 337, 355];

function tint(id: string) {
  let sum = 0;
  for (const ch of id) sum = (sum * 31 + ch.charCodeAt(0)) >>> 0;
  const degrees = Object.hasOwn(tones, id)
    ? tones[id]
    : palette[sum % palette.length];
  return (
    "brightness(0) saturate(100%) invert(40%) sepia(84%) saturate(1875%) hue-rotate(" +
    degrees +
    "deg) brightness(90%)"
  );
}

const bundled = new Set(process.env.CATALOG_LOGOS?.split(","));

function hasLogo(key: string) {
  return bundled.has(key) || Object.hasOwn(colored, key);
}

export function ProviderIcon({
  id,
  iconKey,
}: {
  id: Provider["id"];
  iconKey?: Provider["icon_key"];
}) {
  const [failed, setFailed] = useState<string>();
  const brandKey = id === "assemblyai-llm-gateway" ? "assemblyai" : id;
  const key = iconKey && hasLogo(iconKey) ? iconKey : brandKey;
  if (!hasLogo(key) || failed === key)
    return <Building2 aria-hidden className="logo" />;
  const brand = Object.hasOwn(colored, key) ? colored[key] : undefined;
  const src = brand?.src ?? "/logos/" + encodeURIComponent(key) + ".svg";
  return (
    <Image
      unoptimized
      className="logo"
      src={src}
      style={brand ? undefined : { filter: tint(key) }}
      width={20}
      height={20}
      loading="lazy"
      decoding="async"
      alt=""
      onError={() => setFailed(key)}
    />
  );
}
