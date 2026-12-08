import { handleUpload, type HandleUploadBody } from "@vercel/blob/client";
import { member } from "@/auth";
import { reply } from "@/lib/api";

export const dynamic = "force-dynamic";

const MAX_BYTES = 60 * 1024 * 1024;   // the same limit as the local panel

/** Files go straight from the browser to Vercel Blob (no 4.5 MB function limit); this route only signs the
 * upload, and only for a signed-in team member. Vercel calls it back when the upload is done. */
export async function POST(req: Request) {
  let payload: HandleUploadBody;
  try {
    payload = (await req.json()) as HandleUploadBody;
  } catch {
    return reply({ error: "bad request" }, 400);
  }
  try {
    const result = await handleUpload({
      body: payload,
      request: req,
      onBeforeGenerateToken: async () => {
        const who = await member();
        if (!who) throw new Error("not signed in");
        return { maximumSizeInBytes: MAX_BYTES, addRandomSuffix: true, tokenPayload: JSON.stringify({ by: who }) };
      },
      onUploadCompleted: async () => {},
    });
    return reply(result);
  } catch (e) {
    return reply({ error: e instanceof Error ? e.message : String(e) }, 400);
  }
}
