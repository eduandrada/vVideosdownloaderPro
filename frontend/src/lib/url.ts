const YOUTUBE_STRIP_PARAMS = new Set([
  "list",
  "start_radio",
  "index",
  "si",
  "pp",
  "feature",
  "t",
  "ab_channel",
  "kw",
]);

const SOCIAL_STRIP_PARAMS = new Set([
  "igsh",
  "igshid",
  "fbclid",
  "s",
  "t",
  "mibextid",
  "ref",
  "ref_src",
  "ref_url",
  "share_id",
  "sender_device",
  "sender_web_id",
  "is_from_webapp",
]);

const YT_ID_RE = /^[A-Za-z0-9_-]{11}$/;

function extractFirstHttpUrl(raw: string): string {
  const text = (raw || "").trim();
  if (!text) return "";
  const match = text.match(/https?:\/\/[^\s]+?(?=https?:\/\/|\s|$)/);
  return match ? match[0] : text;
}

/**
 * Normalize media URLs and strip tracking/mix/playlist parameters before sending to backend.
 */
export function sanitizeMediaUrl(input: string): string {
  const cleaned = extractFirstHttpUrl(input);
  if (!cleaned) return "";

  let parsed: URL;
  try {
    parsed = new URL(cleaned);
  } catch {
    return cleaned;
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return cleaned;
  }

  const bareHost = parsed.hostname
    .toLowerCase()
    .replace(/^www\./, "")
    .replace(/^m\./, "")
    .replace(/^mobile\./, "");

  // 1. YouTube canonicalization
  if (bareHost === "youtu.be" || bareHost === "youtube.com" || bareHost === "music.youtube.com") {
    let videoId: string | null = null;
    let isShort = false;

    if (bareHost === "youtu.be") {
      const seg = parsed.pathname.replace(/^\/+/, "").split("/")[0];
      if (YT_ID_RE.test(seg)) videoId = seg;
    } else if (parsed.pathname.startsWith("/shorts/")) {
      const seg = parsed.pathname.slice("/shorts/".length).split("/")[0];
      if (YT_ID_RE.test(seg)) {
        videoId = seg;
        isShort = true;
      }
    } else if (parsed.pathname.startsWith("/live/")) {
      const seg = parsed.pathname.slice("/live/".length).split("/")[0];
      if (YT_ID_RE.test(seg)) videoId = seg;
    } else if (parsed.pathname.startsWith("/embed/")) {
      const seg = parsed.pathname.slice("/embed/".length).split("/")[0];
      if (YT_ID_RE.test(seg)) videoId = seg;
    } else {
      const v = parsed.searchParams.get("v");
      if (v && YT_ID_RE.test(v)) videoId = v;
    }

    if (videoId) {
      return isShort
        ? `https://www.youtube.com/shorts/${videoId}`
        : `https://www.youtube.com/watch?v=${videoId}`;
    }

    for (const key of [...parsed.searchParams.keys()]) {
      const lower = key.toLowerCase();
      if (YOUTUBE_STRIP_PARAMS.has(lower) || lower.startsWith("utm_")) {
        parsed.searchParams.delete(key);
      }
    }
    parsed.hash = "";
    return parsed.toString();
  }

  // 2. Social platforms tracking cleanup
  const isSocial = ["instagram.com", "tiktok.com", "x.com", "twitter.com", "facebook.com", "fb.watch"].some(
    (d) => bareHost === d || bareHost.endsWith(`.${d}`)
  );
  if (isSocial) {
    for (const key of [...parsed.searchParams.keys()]) {
      const lower = key.toLowerCase();
      if (SOCIAL_STRIP_PARAMS.has(lower) || lower.startsWith("utm_")) {
        parsed.searchParams.delete(key);
      }
    }
    parsed.hash = "";
    return parsed.toString();
  }

  // 3. Generic utm_* strip
  for (const key of [...parsed.searchParams.keys()]) {
    if (key.toLowerCase().startsWith("utm_")) {
      parsed.searchParams.delete(key);
    }
  }
  parsed.hash = "";
  return parsed.toString();
}
