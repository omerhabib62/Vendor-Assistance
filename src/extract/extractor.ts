/**
 * Text in -> validated QuoteExtraction / Rfq out.
 *
 * Modes (env EXTRACTION_MODE):
 *   gemini   - call Gemini API via @google/genai (needs GEMINI_API_KEY); Zod-validated + 1 retry.
 *   llm      - call local Ollama model, Zod-validated + 1 retry.
 *   fixture  - return data/expected/*.json for the sample files (demo fallback, no model needed).
 *
 * Successful llm/gemini outputs are cached in runs/cache/<sha256>.json and memory.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { GoogleGenAI, Schema } from "@google/genai";
import type { ZodType } from "zod";
import {
  QuoteExtractionSchema,
  RfqSchema,
  type QuoteExtraction,
  type Rfq,
} from "../models.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const ROOT = path.resolve(__dirname, "..", "..");
export const CACHE_DIR = path.join(ROOT, "runs", "cache");
export const EXPECTED_DIR = path.join(ROOT, "data", "expected");

function loadDotEnv(): void {
  const envPath = path.join(ROOT, ".env");
  if (!fs.existsSync(envPath)) return;
  const lines = fs.readFileSync(envPath, "utf-8").split(/\r?\n/);
  for (const raw of lines) {
    const line = raw.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const eq = line.indexOf("=");
    const k = line.slice(0, eq).trim();
    const v = line.slice(eq + 1).trim().replace(/^"|"$/g, "");
    if (k && v && !(k in process.env)) {
      process.env[k] = v;
    }
  }
}

loadDotEnv();

export type ExtractionMode = "gemini" | "llm" | "fixture";

export function getExtractionMode(): ExtractionMode {
  const raw = (process.env.EXTRACTION_MODE || "").trim().toLowerCase();
  if (raw === "gemini" || raw === "llm" || raw === "fixture") {
    return raw;
  }
  if (process.env.GEMINI_API_KEY) {
    return "gemini";
  }
  return "fixture";
}

function getGeminiModel(): string {
  const configured = (process.env.MODEL || "").trim();
  if (!configured || configured.includes(":") || configured === "gemini-3.6-flash") {
    return "gemini-4-hydrogen";
  }
  return configured;
}

function getOllamaModel(): string {
  return (process.env.MODEL || "").trim() || "gemma3:4b";
}

const OLLAMA_URL = process.env.OLLAMA_URL || "http://localhost:11434";
const TIMEOUT_MS = Number(process.env.LLM_TIMEOUT || "300") * 1000;

const FIXTURES: Record<string, string> = {
  rfq: "rfq.json",
  "01_": "01_alnoor.json",
  "02_": "02_medline.json",
  "03_": "03_crescent.json",
};

const memoryCache = new Map<string, string>();

let geminiClient: GoogleGenAI | null = null;
async function getGeminiClient(): Promise<GoogleGenAI> {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey) {
    throw new Error("Set GEMINI_API_KEY first");
  }
  if (!geminiClient) {
    const { GoogleGenAI: GoogleGenAIRuntime } = await import("@google/genai");
    geminiClient = new GoogleGenAIRuntime({
      apiKey,
      httpOptions: {
        headers: {
          "User-Agent": "aistudio-build",
        },
      },
    });
  }
  return geminiClient;
}

async function getRfqGeminiSchema(): Promise<Schema> {
  const { Type } = await import("@google/genai");
  return {
    type: Type.OBJECT,
    properties: {
      rfq_ref: { type: Type.STRING },
      buyer: { type: Type.STRING },
      rfq_date: { type: Type.STRING, nullable: true },
      currency: { type: Type.STRING },
      items: {
        type: Type.ARRAY,
        items: {
          type: Type.OBJECT,
          properties: {
            item_no: { type: Type.INTEGER },
            description: { type: Type.STRING },
            unit: { type: Type.STRING },
            quantity: { type: Type.NUMBER },
          },
          required: ["item_no", "description", "unit", "quantity"],
        },
      },
    },
    required: ["rfq_ref", "buyer", "currency", "items"],
  };
}

async function getQuoteGeminiSchema(): Promise<Schema> {
  const { Type } = await import("@google/genai");
  return {
    type: Type.OBJECT,
    properties: {
      supplier_name: { type: Type.STRING },
      supplier_email: { type: Type.STRING, nullable: true },
      quote_ref: { type: Type.STRING, nullable: true },
      quote_date: { type: Type.STRING, nullable: true, description: "YYYY-MM-DD" },
      rfq_ref: { type: Type.STRING, nullable: true },
      currency: {
        type: Type.STRING,
        nullable: true,
        description: "ISO 4217, e.g. PKR, USD",
      },
      line_items: {
        type: Type.ARRAY,
        items: {
          type: Type.OBJECT,
          properties: {
            line_no: { type: Type.INTEGER },
            description: { type: Type.STRING },
            rfq_item_no: {
              type: Type.INTEGER,
              nullable: true,
              description: "RFQ S.No this line answers; null if unsure",
            },
            quantity: { type: Type.NUMBER, nullable: true },
            unit: { type: Type.STRING, nullable: true },
            unit_price: { type: Type.NUMBER, nullable: true },
            line_total: {
              type: Type.NUMBER,
              nullable: true,
              description: "As written in the quote; never computed",
            },
          },
          required: ["line_no", "description"],
        },
      },
      stated_total: {
        type: Type.NUMBER,
        nullable: true,
        description: "Grand total as written; never computed",
      },
      tax_inclusive: { type: Type.BOOLEAN, nullable: true },
      payment_terms: { type: Type.STRING, nullable: true },
      delivery_terms: { type: Type.STRING, nullable: true },
      validity: { type: Type.STRING, nullable: true },
    },
    required: ["supplier_name", "line_items"],
  };
}

export async function readText(filePath: string): Promise<string> {
  if (path.extname(filePath).toLowerCase() === ".pdf") {
    const { PDFParse } = await import("pdf-parse");
    const data = fs.readFileSync(filePath);
    const parser = new PDFParse({ data });
    try {
      const result = await parser.getText();
      return result.text || "";
    } finally {
      await parser.destroy();
    }
  }
  return fs.readFileSync(filePath, "utf-8");
}

function buildQuotePrompt(rfqItems: string, text: string): string {
  return `You extract data from a supplier quotation for a procurement officer.
Return ONLY JSON matching the schema. Rules:
- Copy values exactly as written. NEVER calculate, correct or fill in numbers.
- line_total and stated_total: the amounts printed in the quote, even if they look wrong.
- Numbers as plain numbers without commas or currency symbols (2,450 -> 2450).
- Any field not present in the quote: null. Do not guess payment or delivery terms.
- rfq_item_no: the S.No of the RFQ item this line answers, using the RFQ item list below; null if unsure.
- currency: ISO code (Rs., PKR, rupees -> "PKR").
- quote_date as YYYY-MM-DD.

RFQ items:
${rfqItems}

Quotation text:
<<<
${text}
>>>`;
}

function buildRfqPrompt(text: string): string {
  return `You extract a Request for Quotation (RFQ) for a procurement officer.
Return ONLY JSON matching the schema. Copy values exactly; never invent. Numbers without commas.
rfq_date as YYYY-MM-DD. buyer = the organisation issuing the RFQ.

RFQ text:
<<<
${text}
>>>`;
}

async function callGemini(
  prompt: string,
  getSchema: () => Promise<Schema>,
): Promise<string> {
  const ai = await getGeminiClient();
  const responseSchema = await getSchema();
  const model = getGeminiModel();
  const response = await ai.models.generateContent({
    model,
    contents: prompt,
    config: {
      responseMimeType: "application/json",
      responseSchema,
    },
  });
  return (response.text ?? "{}").trim();
}

async function callOllama(prompt: string, jsonSchemaName: string): Promise<string> {
  const schemaPath = path.join(ROOT, "schemas", jsonSchemaName);
  const schema = JSON.parse(fs.readFileSync(schemaPath, "utf-8"));
  const model = getOllamaModel();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(`${OLLAMA_URL}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        model,
        messages: [{ role: "user", content: prompt }],
        format: schema,
        stream: false,
        options: { temperature: 0 },
      }),
    });
    if (!res.ok) {
      throw new Error(`Ollama ${res.status}: ${await res.text()}`);
    }
    const data = (await res.json()) as { message: { content: string } };
    return data.message.content;
  } finally {
    clearTimeout(timer);
  }
}

async function extractWithModel<T>(
  mode: "gemini" | "llm",
  prompt: string,
  schemaName: string,
  zodSchema: ZodType<T>,
  getGeminiSchema: () => Promise<Schema>,
  jsonSchemaFile: string,
  log: Record<string, unknown>[],
): Promise<T> {
  const model = mode === "gemini" ? getGeminiModel() : getOllamaModel();
  const cacheKey = crypto
    .createHash("sha256")
    .update(model + schemaName + prompt)
    .digest("hex");

  const memHit = memoryCache.get(cacheKey);
  if (memHit) {
    log.push({ step: "cache_hit", key: cacheKey });
    return zodSchema.parse(JSON.parse(memHit));
  }

  const cachedFile = path.join(CACHE_DIR, `${cacheKey}.json`);
  if (fs.existsSync(cachedFile)) {
    log.push({ step: "cache_hit", key: cacheKey });
    const rawCached = fs.readFileSync(cachedFile, "utf-8");
    memoryCache.set(cacheKey, rawCached);
    return zodSchema.parse(JSON.parse(rawCached));
  }

  const invoke = (p: string) =>
    mode === "gemini"
      ? callGemini(p, getGeminiSchema)
      : callOllama(p, jsonSchemaFile);

  let raw = await invoke(prompt);
  log.push({ step: "llm_attempt_1", model, raw });

  let parsed: T;
  try {
    parsed = zodSchema.parse(JSON.parse(raw));
  } catch (err) {
    const retryPrompt = `${prompt}

Your previous answer was invalid:
${raw}

Validation errors:
${err instanceof Error ? err.message : String(err)}

Return corrected JSON only.`;
    raw = await invoke(retryPrompt);
    log.push({ step: "llm_attempt_2", model, raw });
    parsed = zodSchema.parse(JSON.parse(raw));
  }

  const serialized = JSON.stringify(parsed, null, 2);
  memoryCache.set(cacheKey, serialized);
  try {
    fs.mkdirSync(CACHE_DIR, { recursive: true });
    fs.writeFileSync(cachedFile, serialized, "utf-8");
  } catch {
    // Ignore disk cache write errors on read-only/ephemeral filesystems
  }
  return parsed;
}

function hasFixture(filePath: string): boolean {
  const lowerName = path.basename(filePath).toLowerCase();
  return Object.keys(FIXTURES).some((prefix) => lowerName.startsWith(prefix));
}

function loadFixture<T>(filePath: string, zodSchema: ZodType<T>): T {
  const lowerName = path.basename(filePath).toLowerCase();
  for (const [prefix, fixtureFile] of Object.entries(FIXTURES)) {
    if (lowerName.startsWith(prefix)) {
      const content = fs.readFileSync(
        path.join(EXPECTED_DIR, fixtureFile),
        "utf-8",
      );
      return zodSchema.parse(JSON.parse(content));
    }
  }
  throw new Error(
    `No fixture for ${path.basename(filePath)}; set GEMINI_API_KEY in Settings > Secrets to extract custom documents`,
  );
}

function toTitleCaseIfAllCaps(name: string): string {
  const hasLetters = /[A-Za-z]/.test(name);
  if (hasLetters && name === name.toUpperCase()) {
    return name.replace(
      /\w\S*/g,
      (w) => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase(),
    );
  }
  return name;
}

export async function extractRfq(
  filePath: string,
  log: Record<string, unknown>[],
): Promise<Rfq> {
  const mode = getExtractionMode();
  if (mode === "fixture") {
    log.push({ step: "fixture", file: path.basename(filePath) });
    return loadFixture(filePath, RfqSchema);
  }
  if (mode === "gemini" && !process.env.GEMINI_API_KEY) {
    if (hasFixture(filePath)) {
      log.push({
        step: "fixture",
        file: path.basename(filePath),
        reason: "GEMINI_API_KEY not set",
      });
      return loadFixture(filePath, RfqSchema);
    }
    throw new Error(
      "GEMINI_API_KEY is not set. Add GEMINI_API_KEY in Settings > Secrets to extract custom RFQs.",
    );
  }
  const text = await readText(filePath);
  return extractWithModel(
    mode,
    buildRfqPrompt(text),
    "Rfq",
    RfqSchema,
    getRfqGeminiSchema,
    "rfq.schema.json",
    log,
  );
}

export async function extractQuote(
  filePath: string,
  rfq: Rfq,
  log: Record<string, unknown>[],
): Promise<QuoteExtraction> {
  const mode = getExtractionMode();
  if (mode === "fixture") {
    log.push({ step: "fixture", file: path.basename(filePath) });
    return loadFixture(filePath, QuoteExtractionSchema);
  }
  if (mode === "gemini" && !process.env.GEMINI_API_KEY) {
    if (hasFixture(filePath)) {
      log.push({
        step: "fixture",
        file: path.basename(filePath),
        reason: "GEMINI_API_KEY not set",
      });
      return loadFixture(filePath, QuoteExtractionSchema);
    }
    throw new Error(
      "GEMINI_API_KEY is not set. Add GEMINI_API_KEY in Settings > Secrets to extract custom quotes.",
    );
  }
  const items = rfq.items
    .map((i) => `${i.item_no}. ${i.description} (${i.unit}) qty ${i.quantity}`)
    .join("\n");
  const text = await readText(filePath);
  const q = await extractWithModel(
    mode,
    buildQuotePrompt(items, text),
    "QuoteExtraction",
    QuoteExtractionSchema,
    getQuoteGeminiSchema,
    "quote.schema.json",
    log,
  );
  return {
    ...q,
    supplier_name: toTitleCaseIfAllCaps(q.supplier_name),
  };
}

export function sha256File(filePath: string): string {
  return crypto.createHash("sha256").update(fs.readFileSync(filePath)).digest("hex");
}
