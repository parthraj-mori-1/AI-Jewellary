import { useState, useRef, useCallback } from "react";
import type { ChangeEvent, DragEvent } from "react";
import api from "../../services/api";
import type { TryOnResponse, ErrorResponse } from "../../types";
import type { AxiosError } from "axios";

// Accepted formats and constraints per Requirement 6.8, 6.10
const ACCEPTED_FORMATS = ["image/jpeg", "image/png", "image/webp"];
const MAX_FILE_SIZE_MB = 10;
const MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024;
const MIN_RESOLUTION = 500;

interface PhotoUploadProps {
  /** The jewelry design image ID to try on */
  jewelryImageId: string;
  /** Callback when try-on generation succeeds */
  onTryOnComplete: (result: TryOnResponse) => void;
  /** Whether a photo has been previously uploaded in this session */
  hasExistingPhoto: boolean;
  /** Callback when reuse photo toggle changes */
  onReuseToggle?: (reuse: boolean) => void;
}

/**
 * Validates image resolution by loading it into an Image element.
 * Rejects images below 500x500 pixels (Requirement 6.10).
 */
function validateResolution(file: File): Promise<{ width: number; height: number }> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const url = URL.createObjectURL(file);
    img.onload = () => {
      URL.revokeObjectURL(url);
      if (img.width < MIN_RESOLUTION || img.height < MIN_RESOLUTION) {
        reject(
          new Error(
            `Photo resolution is ${img.width}×${img.height}px. Minimum required resolution is ${MIN_RESOLUTION}×${MIN_RESOLUTION}px.`
          )
        );
      } else {
        resolve({ width: img.width, height: img.height });
      }
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("Unable to read image. Please upload a valid image file."));
    };
    img.src = url;
  });
}

export default function PhotoUpload({
  jewelryImageId,
  onTryOnComplete,
  hasExistingPhoto,
  onReuseToggle,
}: PhotoUploadProps) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [reusePhoto, setReusePhoto] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  /**
   * Client-side validation for format and size (Requirement 6.8).
   */
  const validateFile = useCallback((file: File): string | null => {
    if (!ACCEPTED_FORMATS.includes(file.type)) {
      return `Unsupported format "${file.type}". Accepted formats: JPEG, PNG, and WebP.`;
    }
    if (file.size > MAX_FILE_SIZE_BYTES) {
      return `File size exceeds ${MAX_FILE_SIZE_MB} MB limit. Please upload a smaller image.`;
    }
    return null;
  }, []);

  const handleFileSelect = useCallback(
    async (file: File) => {
      setError(null);

      // Client-side format/size validation
      const validationError = validateFile(file);
      if (validationError) {
        setError(validationError);
        setSelectedFile(null);
        setPreviewUrl(null);
        return;
      }

      // Resolution validation (Requirement 6.10)
      try {
        await validateResolution(file);
      } catch (err) {
        setError((err as Error).message);
        setSelectedFile(null);
        setPreviewUrl(null);
        return;
      }

      setSelectedFile(file);
      setPreviewUrl(URL.createObjectURL(file));
    },
    [validateFile]
  );

  const handleInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      handleFileSelect(file);
    }
  };

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) {
      handleFileSelect(file);
    }
  };

  const handleReuseToggle = () => {
    const newValue = !reusePhoto;
    setReusePhoto(newValue);
    onReuseToggle?.(newValue);
  };

  /**
   * Submit try-on request to POST /api/v1/tryon/generate
   * Sends multipart form data with jewelry_image_id and optional user_photo.
   * Supports reuse_photo=true to skip re-uploading (Requirement 6.9).
   */
  const handleSubmit = async () => {
    setError(null);

    if (!reusePhoto && !selectedFile) {
      setError("Please upload a photo or enable photo reuse.");
      return;
    }

    setLoading(true);

    try {
      const formData = new FormData();
      formData.append("jewelry_image_id", jewelryImageId);
      formData.append("reuse_photo", String(reusePhoto));

      if (!reusePhoto && selectedFile) {
        formData.append("user_photo", selectedFile);
      }

      const response = await api.post<TryOnResponse>("/tryon/generate", formData, {
        headers: { "Content-Type": "multipart/form-data" },
        timeout: 25000, // 20s processing + 5s network buffer
      });

      onTryOnComplete(response.data);
    } catch (err) {
      const axiosError = err as AxiosError<ErrorResponse>;
      if (axiosError.response?.data?.error) {
        const apiError = axiosError.response.data.error;
        // Display specific error messages for known issues (Requirements 6.3, 6.6, 6.10)
        setError(apiError.message);
      } else if (axiosError.code === "ECONNABORTED") {
        setError("Try-on generation timed out. Please try again.");
      } else {
        setError("An unexpected error occurred. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  };

  const openFilePicker = () => {
    fileInputRef.current?.click();
  };

  return (
    <div className="photo-upload">
      <h3>Virtual Try-On</h3>
      <p>Upload a single-person photo to see how the jewelry looks on you.</p>

      {/* Reuse Photo Toggle (Requirement 6.9) */}
      {hasExistingPhoto && (
        <label className="photo-upload__reuse-toggle">
          <input
            type="checkbox"
            checked={reusePhoto}
            onChange={handleReuseToggle}
            aria-label="Reuse previously uploaded photo"
          />
          <span>Reuse previously uploaded photo</span>
        </label>
      )}

      {/* Upload area - hidden when reusing photo */}
      {!reusePhoto && (
        <div
          className={`photo-upload__dropzone ${isDragging ? "photo-upload__dropzone--active" : ""}`}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          onClick={openFilePicker}
          role="button"
          tabIndex={0}
          aria-label="Upload photo for virtual try-on"
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              openFilePicker();
            }
          }}
        >
          {previewUrl ? (
            <img
              src={previewUrl}
              alt="Selected photo preview"
              className="photo-upload__preview"
            />
          ) : (
            <div className="photo-upload__placeholder">
              <span className="photo-upload__icon" aria-hidden="true">📷</span>
              <p>Drag & drop a photo here, or click to browse</p>
              <p className="photo-upload__hint">
                JPEG, PNG, or WebP · Max {MAX_FILE_SIZE_MB} MB · Min {MIN_RESOLUTION}×{MIN_RESOLUTION}px
              </p>
            </div>
          )}

          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPTED_FORMATS.join(",")}
            onChange={handleInputChange}
            className="photo-upload__input"
            aria-hidden="true"
            tabIndex={-1}
          />
        </div>
      )}

      {/* Error display with specific messages (Requirements 6.3, 6.6, 6.8, 6.10) */}
      {error && (
        <div className="photo-upload__error" role="alert" aria-live="assertive">
          <span className="photo-upload__error-icon" aria-hidden="true">⚠️</span>
          <span>{error}</span>
        </div>
      )}

      {/* Submit button */}
      <button
        type="button"
        className="photo-upload__submit"
        onClick={handleSubmit}
        disabled={loading || (!reusePhoto && !selectedFile)}
        aria-busy={loading}
      >
        {loading ? "Generating try-on..." : "Try On Jewelry"}
      </button>
    </div>
  );
}
