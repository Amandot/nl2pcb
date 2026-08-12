import { openai } from "@ai-sdk/openai";
import { frontendTools } from "@assistant-ui/react-ai-sdk";
import {
  streamText,
  convertToModelMessages,
  type UIMessage,
  type JSONSchema7,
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
