export interface ProviderConfig {
  id: string;
  name: string;
  provider_type: "llama_cpp" | "lm_studio" | "ollama" | "openai_compat";
  base_url: string;
  api_key?: string | null;
  model_id: string;
  context_window: number;
  max_output_tokens: number;
  temperature: number;
  top_p?: number;
  timeout?: number;
  streaming?: boolean;
  supports_tools?: boolean;
  supports_vision?: boolean;
  is_active: boolean;
  extra_params?: Record<string, any>;
  status?: string;
}

export interface SessionItem {
  id: string;
  title: string;
  status: string;
  pinned: boolean;
  model_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant" | "tool" | "error" | "system";
  content: string;
  metadata?: {
    skills?: string[];
    tool_calls?: Array<{
      id: string;
      function: { name: string; arguments: string };
    }>;
    tool_call_id?: string;
    tool_name?: string;
    timings?: { predicted_per_second?: number; prompt_per_second?: number };
    usage?: { total_tokens?: number };
    context_stats?: { total_estimated_tokens?: number; context_window?: number };
    attachments?: Array<{ name: string; kind: string; data_url?: string; path?: string }>;
    sources?: Array<{ title: string; url: string }>;
  };
  created_at?: string;
}

export interface ToolDef {
  id: string;
  name: string;
  description: string;
  category: string;
  risk_level: string;
  enabled: boolean;
}

export interface PluginDef {
  id: string;
  name: string;
  version: string;
  description: string;
  author: string;
  origin: "system" | "developer";
  enabled: boolean;
  tools: string[];
  error?: string | null;
  directory: string;
}

export interface SkillDef {
  id: string;
  name: string;
  description: string;
  category: string;
  priority: number;
  enabled: boolean;
  required_tools: string[];
  triggers?: string[];
  instructions?: string;
}

export interface MemoryItem {
  id: string;
  category: string;
  content: string;
  source: string;
  relevance: number;
}

export interface LocalGgufModel {
  filename: string;
  alias: string;
  display_name?: string;
  subtitle?: string;
  description?: string;
  family?: string;
  context_window?: number;
  max_output_tokens?: number;
  supports_thinking?: boolean;
  supports_vision?: boolean;
  input_price_per_1m?: number | null;
  output_price_per_1m?: number | null;
  is_paid?: boolean;
  price_label?: string;
  size_gb: number | null;
  active: boolean;
  profile?: {
    context_window?: number;
    max_output_tokens?: number;
    temperature?: number;
    top_p?: number;
    top_k?: number;
    repetition_penalty?: number;
    native_tools?: boolean;
  };
}

export interface SystemHardware {
  cpu_threads: number;
  total_ram_gb: number;
  free_ram_gb: number;
  gpu_name: string;
  vram_total_mb: number;
  vram_free_mb: number;
  vulkan_available?: boolean;
  cuda_available?: boolean;
  recommended: Record<string, any>;
}

export interface LocalModelRecommendation extends LocalGgufModel {
  fit: "gpu" | "gpu_after_unload" | "hybrid" | "cpu" | "insufficient";
  fit_label: string;
  explanation: string;
  task: string;
  context_window: number;
  estimated_vram_gb: number;
  estimated_ram_gb: number;
  measured_tps: number | null;
  measured_here: boolean;
  benchmark?: {
    prompt_tokens_per_second?: number;
    generation_tokens_per_second?: number;
    measured_at?: string;
    gpu_name?: string;
    context_window?: number;
    model_size_mb?: number;
  } | null;
}

export interface ModelRecommendationsResponse {
  hardware: SystemHardware;
  models: LocalModelRecommendation[];
  search_hint: { query: string; reason: string };
  estimate_note: string;
}

export type ThinkingEffort = "disabled" | "fast" | "medium" | "high";
export type PermissionMode = "auto" | "read_only";

export interface AttachmentItem {
  name: string;
  kind: "image" | "text" | "binary";
  content: string;
}
