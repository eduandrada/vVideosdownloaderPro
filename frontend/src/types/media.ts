export interface PlatformInfo {
  id: "youtube" | "instagram" | "tiktok" | "twitter" | "facebook" | "pinterest" | "generic";
  name: string;
  badge_color: string;
  hex_color: string;
}

export interface VideoFormat {
  format_id: string;
  quality_label: string;
  height: number;
  fps: number;
  ext: string;
  vcodec?: string;
  acodec?: string;
  size_mb: number | null;
  has_audio: boolean;
  needs_merge?: boolean;
  note: string;
  url?: string | null;
}

export interface AudioFormat {
  label: string;
  ext: string;
  bitrate: string;
  size_mb: number | null;
}

export interface ImageFormat {
  label: string;
  url: string;
  ext: string;
  width?: number;
  height?: number;
}

export interface MediaPreview {
  type: "video" | "embed" | "image";
  direct_video_url?: string | null;
  embed_url?: string | null;
}

export interface MediaMetadata {
  canonical_url?: string;
  title: string;
  uploader: string;
  duration: number;
  duration_formatted: string;
  thumbnail: string;
  platform: PlatformInfo;
  view_count?: number;
  upload_date?: string;
  video_formats: VideoFormat[];
  audio_formats: AudioFormat[];
  image_formats: ImageFormat[];
  is_direct_streamable: boolean;
  preview?: MediaPreview;
  suggested_mode?: "video" | "audio" | "image";
}

export interface MediaValidationReport {
  valid: boolean;
  size_bytes: number;
  sha256?: string | null;
  probe_tool: string;
  container: string;
  duration: number;
  has_video: boolean;
  has_audio: boolean;
  vcodec?: string | null;
  acodec?: string | null;
  width?: number | null;
  height?: number | null;
}

export interface TaskProgress {
  id: string;
  status:
    | "queued"
    | "received"
    | "analyzing"
    | "analyzing_format"
    | "downloading"
    | "merging"
    | "transcoding"
    | "converting"
    | "validating"
    | "completed"
    | "cancelled"
    | "failed"
    | "not_found";
  progress: number;
  speed?: string;
  eta?: string;
  step?: string;
  message?: string;
  filename?: string;
  file_size?: number;
  sha256?: string | null;
  validation?: MediaValidationReport | null;
  error?: string | null;
  error_code?: string | null;
}

export interface DownloadOptions {
  url: string;
  mode: "video" | "audio" | "image";
  format_id?: string;
  output_format?: string;
  bitrate?: string;
  preset?: string;
  trim_start?: number;
  trim_end?: number;
  title?: string;
  uploader?: string;
  duration?: number;
  thumbnail?: string;
}
