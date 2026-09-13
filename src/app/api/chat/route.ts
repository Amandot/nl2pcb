import { openai } from "@ai-sdk/openai";
import { frontendTools } from "@assistant-ui/react-ai-sdk";
import {
  streamText,
  convertToModelMessages,
  type UIMessage,
  type JSONSchema7,
  tool,
  jsonSchema,
} from "ai";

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
    } catch (_err) {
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
      model: openai("gpt-4o-mini"),
      messages: await convertToModelMessages(messages),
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
                return {
                  success: true,
                  spec: data.spec,
                  message: "Successfully parsed the specification. You should confirm these details with the user."
                };
              } else if (response.status === 400 && data.detail && data.detail.includes("Under-confident")) {
                // If under-confident, get clarification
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
            } catch (err: any) {
              return { success: false, error: err.message };
            }
          }
        })
      },
      ...(system === undefined ? {} : { system }),
    });

    return result.toUIMessageStreamResponse();
  } catch (err: any) {
    return new Response(
      JSON.stringify({ error: err.message || "Failed to process chat request" }),
      { status: 500, headers: { "Content-Type": "application/json" } }
    );
  }
}
