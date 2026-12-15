import React, { useState } from "react";
import { ArrowLeft, Gauge, Sparkles } from "lucide-react";
import { api } from "../services/api";
import { CustomSelect } from "./CustomSelect";
import { ToggleSwitch } from "./ToggleSwitch";
import type { ProviderConfig } from "../types/api";

interface Props {
  provider: ProviderConfig;
  isNew?: boolean;
  onCancel: () => void;
  onSave: (payload: Partial<ProviderConfig> & { id: string }) => Promise<void>;
}

const FieldRow: React.FC<{ label: string; desc: string; children: React.ReactNode }> = ({
  label,
  desc,
  children,
}) => (
  <div className="flex flex-col justify-between gap-2 py-3.5 sm:flex-row sm:items-center">
    <div className="pr-4">
      <div className="text-sm font-medium text-zinc-100">{label}</div>
      <div className="mt-0.5 text-xs text-zinc-400">{desc}</div>
    </div>
    <div className="shrink-0 sm:w-64">{children}</div>
  </div>
);

export const ProviderEditor: React.FC<Props> = ({ provider, isNew, onCancel, onSave }) => {
  const [form, setForm] = useState<ProviderConfig>({
    ...provider,
    extra_params: {
      n_gpu_layers: "all",
      batch_size: 2048,
      ubatch_size: 512,
      threads: 16,
      flash_attn: true,
      cache_type_v: "q8_0",
      ...(provider.extra_params || {}),
    },
  });
  const [saving, setSaving] = useState(false);
  const [benchState, setBenchState] = useState<string>("");
  const [runningBench, setRunningBench] = useState(false);

  const setExtra = (key: string, val: unknown) => {
    setForm((prev) => ({
      ...prev,
      extra_params: { ...(prev.extra_params || {}), [key]: val },
    }));
  };

  const applyRecommended = (rec: Record<string, any>) => {
    setForm((prev) => ({
      ...prev,
      context_window: Number(rec.context_window ?? prev.context_window),
      extra_params: {
        ...(prev.extra_params || {}),
        n_gpu_layers: rec.n_gpu_layers ?? prev.extra_params?.n_gpu_layers,
        batch_size: rec.batch_size ?? prev.extra_params?.batch_size,
        ubatch_size: rec.ubatch_size ?? prev.extra_params?.ubatch_size,
        threads: rec.threads ?? prev.extra_params?.threads,
        flash_attn: rec.flash_attn ?? prev.extra_params?.flash_attn,
        cache_type_v: rec.cache_type_v ?? prev.extra_params?.cache_type_v,
      },
    }));
  };

  const handleDetectHardware = async () => {
    const hw = await api.getHardware();
    applyRecommended(hw.recommended);
    setBenchState(
      `Detectado: ${hw.gpu_name} (${hw.vram_total_mb} MiB VRAM) · ${hw.cpu_threads} threads · ${hw.total_ram_gb} GB RAM`
    );
  };

  const handleBenchmark = async () => {
    setRunningBench(true);
    setBenchState("Executando benchmark no hardware local...");
    try {
      const res = await api.benchmarkModel(form.id, form.model_id);
      if (res.ok && res.recommended) {
        applyRecommended(res.recommended);
        setBenchState(
          `Melhor resultado: ${res.best_prompt_tps} t/s (prompt) · ${res.best_gen_tps} t/s (geração) — aplicado.`
        );
      } else {
        setBenchState(res.error || "Não foi possível concluir o benchmark.");
      }
    } finally {
      setRunningBench(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSave(form);
      onCancel();
    } finally {
      setSaving(false);
    }
  };

  const selectCls =
    "w-full rounded-xl border border-white/10 bg-[#0d0d0d] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-emerald-500";
  const inputCls =
    "w-full rounded-xl border border-white/10 bg-[#0d0d0d] px-3 py-2 text-xs text-zinc-100 outline-none focus:border-emerald-500";

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <button
          onClick={onCancel}
          className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs text-zinc-400 hover:bg-white/5 hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Voltar para provedores</span>
        </button>
        <button
          disabled={saving}
          onClick={handleSave}
          className="rounded-xl bg-emerald-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
        >
          {saving ? "Salvando..." : "Salvar provedor"}
        </button>
      </div>

      <div>
        <h2 className="text-base font-semibold text-white">
          {isNew ? "Novo Provedor Customizado" : `Editar: ${provider.name}`}
        </h2>
        <p className="mt-0.5 text-xs text-zinc-400">
          Configure conexão, janela de contexto e parâmetros de execução deste provedor.
        </p>
        {!isNew && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleDetectHardware}
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-zinc-200 hover:bg-white/10"
            >
              <Sparkles className="h-3.5 w-3.5 text-emerald-400" />
              <span>Detectar melhor configuração</span>
            </button>
            {form.provider_type === "llama_cpp" && (
              <button
                type="button"
                disabled={runningBench}
                onClick={handleBenchmark}
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs text-zinc-200 hover:bg-white/10 disabled:opacity-50"
              >
                <Gauge className="h-3.5 w-3.5 text-sky-400" />
                <span>{runningBench ? "Rodando benchmark..." : "Modo Benchmark"}</span>
              </button>
            )}
          </div>
        )}
        {benchState && <div className="mt-2 text-xs text-emerald-400">{benchState}</div>}
      </div>

      <div className="divide-y divide-white/[0.06]">
        {isNew && (
          <FieldRow label="Identificador" desc="ID único sem espaços (ex.: meu_servidor_vllm).">
            <input
              value={form.id}
              onChange={(e) => setForm({ ...form, id: e.target.value.replace(/\s+/g, "_").toLowerCase() })}
              className={inputCls}
            />
          </FieldRow>
        )}

        <FieldRow label="Nome de exibição" desc="Nome amigável mostrado na lista de provedores.">
          <input
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            className={inputCls}
          />
        </FieldRow>

        <FieldRow label="Tipo de Provedor" desc="Define o adaptador de API e descoberta de modelos.">
          <CustomSelect
            value={form.provider_type}
            onChange={(v) => setForm({ ...form, provider_type: v as ProviderConfig["provider_type"] })}
            options={[
              { value: "llama_cpp", label: "llama.cpp (Local Gerenciado)" },
              { value: "lm_studio", label: "LM Studio" },
              { value: "ollama", label: "Ollama" },
              { value: "openai_compat", label: "OpenAI / Customizado" },
            ]}
          />
        </FieldRow>

        <FieldRow label="URL Base" desc="Endereço do servidor da API (ex.: http://127.0.0.1:8080).">
          <input
            value={form.base_url}
            onChange={(e) => setForm({ ...form, base_url: e.target.value })}
            className={inputCls}
          />
        </FieldRow>

        <FieldRow label="Modelo Padrão" desc="Identificador do modelo enviado nas requisições.">
          <input
            value={form.model_id}
            onChange={(e) => setForm({ ...form, model_id: e.target.value })}
            className={inputCls}
          />
        </FieldRow>

        <FieldRow label="API Key (opcional)" desc="Necessária apenas para provedores externos autenticados.">
          <input
            type="password"
            value={form.api_key || ""}
            onChange={(e) => setForm({ ...form, api_key: e.target.value || null })}
            placeholder="Opcional"
            className={inputCls}
          />
        </FieldRow>

        <FieldRow label="Janela de Contexto" desc="Total máximo de tokens de entrada + saída suportados.">
          <CustomSelect
            value={form.context_window}
            onChange={(v) => setForm({ ...form, context_window: Number(v) })}
            options={[
              { value: 4096, label: "4.096 tokens (Leve)" },
              { value: 8192, label: "8.192 tokens (Padrão)" },
              { value: 16384, label: "16.384 tokens (Longo)" },
              { value: 32768, label: "32.768 tokens (Estendido)" },
              { value: 65536, label: "65.536 tokens (Ultra)" },
            ]}
          />
        </FieldRow>

        <FieldRow label="Máximo de Saída" desc="Limite de tokens que o modelo pode gerar por turno.">
          <CustomSelect
            value={form.max_output_tokens}
            onChange={(v) => setForm({ ...form, max_output_tokens: Number(v) })}
            options={[
              { value: 512, label: "512 tokens (Curto)" },
              { value: 1024, label: "1.024 tokens (Moderado)" },
              { value: 2048, label: "2.048 tokens (Padrão)" },
              { value: 4096, label: "4.096 tokens (Longo)" },
              { value: 8192, label: "8.192 tokens (Extenso)" },
            ]}
          />
        </FieldRow>

        <FieldRow label="Temperatura" desc="Controla a criatividade (menor = mais preciso, maior = mais criativo).">
          <CustomSelect
            value={form.temperature}
            onChange={(v) => setForm({ ...form, temperature: Number(v) })}
            options={[
              { value: 0.1, label: "0.1 — Muito preciso (código/fatos)" },
              { value: 0.3, label: "0.3 — Conservador" },
              { value: 0.6, label: "0.6 — Equilibrado (Padrão)" },
              { value: 0.8, label: "0.8 — Criativo" },
              { value: 1.0, label: "1.0 — Muito criativo" },
            ]}
          />
        </FieldRow>

        <FieldRow label="Suporte a Tools" desc="Permite envio de definições de ferramentas (function calling).">
          <div className="flex justify-end">
            <ToggleSwitch
              checked={form.supports_tools ?? true}
              onChange={(v) => setForm({ ...form, supports_tools: v })}
            />
          </div>
        </FieldRow>

        <FieldRow label="Suporte a Visão (Imagens)" desc="Habilita o envio e análise de imagens quando o modelo for multimodal.">
          <div className="flex justify-end">
            <ToggleSwitch
              checked={Boolean(form.extra_params?.supports_vision ?? form.supports_vision ?? false)}
              onChange={(v) => {
                setForm({ ...form, supports_vision: v });
                setExtra("supports_vision", v);
              }}
            />
          </div>
        </FieldRow>

        {form.provider_type === "llama_cpp" && (
          <>
            <FieldRow label="Camadas na GPU" desc="Quantas camadas do modelo vão para a VRAM da placa de vídeo.">
              <CustomSelect
                value={String(form.extra_params?.n_gpu_layers ?? "all")}
                onChange={(v) => setExtra("n_gpu_layers", v)}
                options={[
                  { value: "all", label: "Todas (all — Recomendado)" },
                  { value: "99", label: "99 camadas" },
                  { value: "24", label: "24 camadas" },
                  { value: "12", label: "12 camadas" },
                  { value: "0", label: "0 (Somente CPU)" },
                ]}
              />
            </FieldRow>

            <FieldRow label="Batch Size" desc="Tamanho do lote de processamento de prompt; valores maiores aceleram leitura de texto longo.">
              <CustomSelect
                value={Number(form.extra_params?.batch_size ?? 2048)}
                onChange={(v) => setExtra("batch_size", Number(v))}
                options={[
                  { value: 512, label: "512 (Baixo uso de memória)" },
                  { value: 1024, label: "1.024 (Intermediário)" },
                  { value: 2048, label: "2.048 (Alto desempenho)" },
                ]}
              />
            </FieldRow>

            <FieldRow label="Microbatch (ubatch)" desc="Sub-lote interno na GPU para equilibrar velocidade e estabilidade.">
              <CustomSelect
                value={Number(form.extra_params?.ubatch_size ?? 512)}
                onChange={(v) => setExtra("ubatch_size", Number(v))}
                options={[
                  { value: 256, label: "256" },
                  { value: 512, label: "512 (Recomendado)" },
                  { value: 1024, label: "1.024" },
                ]}
              />
            </FieldRow>

            <FieldRow label="Threads de CPU" desc="Quantidade de threads de CPU usadas para processamento auxiliar.">
              <CustomSelect
                value={Number(form.extra_params?.threads ?? 16)}
                onChange={(v) => setExtra("threads", Number(v))}
                options={[
                  { value: 4, label: "4 threads" },
                  { value: 8, label: "8 threads" },
                  { value: 12, label: "12 threads" },
                  { value: 16, label: "16 threads" },
                  { value: 32, label: "32 threads" },
                ]}
              />
            </FieldRow>

            <FieldRow label="Tipo do Cache V" desc="q8_0 reduz pela metade o uso de VRAM do cache V sem perda relevante.">
              <CustomSelect
                value={String(form.extra_params?.cache_type_v ?? "q8_0")}
                onChange={(v) => setExtra("cache_type_v", v)}
                options={[
                  { value: "q8_0", label: "q8_0 (Economia de VRAM)" },
                  { value: "f16", label: "f16 (Precisão total)" },
                ]}
              />
            </FieldRow>

            <FieldRow label="Flash Attention" desc="Acelera geração e reduz consumo de memória em contextos longos.">
              <div className="flex justify-end">
                <ToggleSwitch
                  checked={Boolean(form.extra_params?.flash_attn ?? true)}
                  onChange={(v) => setExtra("flash_attn", v)}
                />
              </div>
            </FieldRow>
          </>
        )}
      </div>
    </div>
  );
};
