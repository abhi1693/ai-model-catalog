import {
  Braces,
  Brain,
  ChartNoAxesColumn,
  Database,
  Eye,
  FileJson,
  FileText,
  Gauge,
  GitFork,
  Layers,
  ListTree,
  type LucideIcon,
  MousePointer2,
  Paperclip,
  Puzzle,
  Radio,
  Settings2,
  SquareFunction,
  Wrench,
} from "lucide-react";

const icons: Record<string, LucideIcon> = {
  attachment: Paperclip,
  batch: Layers,
  cache: Database,
  effort_updates: Gauge,
  function_calling: SquareFunction,
  json_mode: Braces,
  parallel_tool_calls: GitFork,
  reasoning: Brain,
  response_format: FileText,
  stream_usage: ChartNoAxesColumn,
  streaming: Radio,
  structured_output: FileJson,
  structured_outputs: ListTree,
  system_updates: Settings2,
  tool_choice: MousePointer2,
  tools: Wrench,
  vision: Eye,
};

export function CapabilityIcon({ name }: { name: string }) {
  const Icon = Object.hasOwn(icons, name) ? icons[name] : Puzzle;
  return <Icon className="capability-icon" size={16} aria-hidden="true" />;
}
