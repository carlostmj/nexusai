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

export type ThinkingEffort = "disabled" | "fast" | "medium" | "high";
export type PermissionMode = "auto" | "read_only";

export interface AttachmentItem {
  name: string;
  kind: "image" | "text" | "binary";
  content: string;
}
