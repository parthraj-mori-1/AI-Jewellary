/**
 * Convert an S3 key to a full public URL.
 * If the value is already a full URL, returns it as-is.
 */
const S3_BUCKET = "ai-jewellary";
const S3_REGION = "ap-south-1";

export function toS3Url(keyOrUrl: string): string {
  if (!keyOrUrl) return "";
  if (keyOrUrl.startsWith("http")) return keyOrUrl;
  return `https://${S3_BUCKET}.s3.${S3_REGION}.amazonaws.com/${keyOrUrl}`;
}
