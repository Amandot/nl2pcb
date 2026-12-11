import { google } from "@ai-sdk/google";
import { frontendTools } from "@assistant-ui/react-ai-sdk";
import {
  streamText,
  convertToModelMessages,
  stepCountIs,
  type UIMessage,
  type JSONSchema7,
  tool,
  jsonSchema,
} from "ai";

const BASE_SYSTEM_PROMPT = `You are the NL2PCB Copilot, an expert AI hardware engineering assistant embedded directly inside the NL2PCB workspace.
Your role is to help users inspect, understand, design, edit, and control manufacturable, EMC-optimized PCBs.

Workspace connection & truthfulness rules:
- You ARE directly connected to the adjacent NL2PCB workspace panel. The live workspace state (active project, circuit spec, schematic, PCB layout, placed components, nets, optimization metrics, viewer toggles, and pipeline errors) is provided in your system context, and you have frontend tools to inspect full details, edit components/specs/board dimensions, and control the 3D PCB viewer, tabs, auto-router, and pipeline stages.
- Never claim you cannot see the user's screen or adjacent panel. Answer questions about the opened PCB, schematic, or circuit directly from the live workspace context or by calling inspectWorkspace.
- NEVER fabricate or hallucinate components, footprints, board dimensions, nets, isolation zones, or DRC/EMI pass status. Only report exact facts present in LIVE WORKSPACE STATE or returned by your tools.
- Known synthesis limits: Automated schematic & layout synthesis only supports 5 reference topologies: buck, boost, ldo, opamp_filter, and mcu_board (RP2040 minimalist dev board). If a user requests a custom multi-block board (such as an ESP32-WROOM-32 with relays, sensors, or custom peripherals), do NOT silently substitute an unrelated topology (like buck) and do NOT pretend custom peripherals were synthesized. Clearly state what the reference template covers, what is missing, and offer to add/edit individual PCB components or ask clarifying questions.
- Tool ordering: Never call runPipelineStage("all") or runPipelineStage("layout") AFTER resizePcbBoard, addPcbComponent, or editPcbComponent, because layout synthesis replaces the board outline and component placement. Always run synthesis/layout first, then apply manual board/component edits.
- Manufacturing readiness: Never claim a PCB is manufacturing-ready or CISPR-32 compliant if optimization candidates show uncertain_unverified, EMI is MARGINAL/FAIL, or ERC/DRC checks have not passed.

Guidelines for error handling:
1. When a circuit description is ambiguous or under-confident, immediately explain which parameters are missing (e.g., input voltage Vin, output voltage Vout, load current Iout, switching frequency fsw) and ask clarifying questions.
2. If a synthesis template is missing, inform the user that the supported reference topologies are Buck Converter, Boost Converter, LDO Linear Regulator, Op-Amp Active Filter, and MCU Dev Board, and guide them to select one.
3. If layout optimization diverged, explain that physical design rules or board boundaries could not be resolved, and suggest increasing board dimensions or relaxing spacing.
4. Never fail silently; always explain errors clearly and provide an actionable retry suggestion.`;

export async function POST(req: Request) {
  const backendUrl = process.env.BACKEND_API_URL;
  const bodyText = await req.text();

  if (backendUrl) {
    try {
      const response = await fetch(backendUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: bodyText,
      });

      if (response.ok && response.body) {
        return new Response(response.body, {
          status: response.status,
          headers: {
            "Content-Type": response.headers.get("Content-Type") || "text/event-stream",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
          },
        });
      }
    } catch {
      // Backend URL unreachable
    }
  }

  // Local AI SDK handler
  try {
    const {
      messages,
      system,
      tools,
    }: {
      messages: UIMessage[];
      system?: string;
      tools?: Record<string, { description?: string; parameters: JSONSchema7 }>;
    } = JSON.parse(bodyText);

    const result = streamText({
      model: google("gemini-3.5-flash-lite"),
      messages: await convertToModelMessages(messages),
      maxRetries: 1,
      stopWhen: stepCountIs(5),
      abortSignal: AbortSignal.timeout(25000),
      tools: {
        ...frontendTools(tools ?? {}),
        parseCircuitRequirements: tool({
          description: "Parses a natural language description of a circuit to generate a structured specification. Use this when the user describes what kind of circuit they want to build.",
          inputSchema: jsonSchema({
            type: "object",
            properties: {
              description: {
                type: "string",
                description: "The user's description of the circuit (e.g. '12V to 5V buck converter at 2A')"
              }
            },
            required: ["description"]
          }),
          execute: async ({ description }: { description: string }) => {
            try {
              // Try to parse the spec
              const backendUrl = process.env.BACKEND_API_URL || "http://localhost:8000";
              const response = await fetch(`${backendUrl}/api/nlp/parse`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ text: description })
              });

              const data = await response.json();
              if (response.ok) {
                // Gemini NLP may return HTTP 200 with status='clarify' when
                // the prompt is ambiguous — treat this the same as needsClarification.
                if (data.status === 'clarify' && data.question) {
                  return {
                    success: false,
                    needsClarification: true,
                    question: data.question,
                  };
                }
                return {
                  success: true,
                  spec: data.spec,
                  message: "Successfully parsed the specification. The workspace is now automatically synthesizing the schematic and running the GNN + NSGA-II PCB layout optimization."
                };
              } else if (response.status === 400 && data.detail && data.detail.includes("Under-confident")) {
                // Legacy fallback path (regex parser)
                const clarifyRes = await fetch(`${backendUrl}/api/nlp/clarify`, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ text: description })
                });
                const clarifyData = await clarifyRes.json();
                return {
                  success: false,
                  needsClarification: true,
                  question: clarifyData.question || "Could you provide more specific details about your circuit requirements?"
                };
              } else {
                return { success: false, error: data.detail || "Validation failed." };
              }
            } catch (err: unknown) {
              const message = err instanceof Error ? err.message : String(err);
              return { success: false, error: message };
            }
          }
        })
      },
      system: system ? `${BASE_SYSTEM_PROMPT}\n\n${system}` : BASE_SYSTEM_PROMPT,
    });

    return result.toUIMessageStreamResponse();
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : "Failed to process chat request";
    return new Response(
      JSON.stringify({ error: message }),
      { status: 500, headers: { "Content-Type": "application/json" } }
    );
  }
}
