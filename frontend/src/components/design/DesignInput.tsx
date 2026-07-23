import { useState, useRef, useCallback } from "react";
import type { ChangeEvent, DragEvent, FormEvent } from "react";

const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_FILE_SIZE = 10 * 1024 * 1024; // 10 MB
const MIN_TEXT_LENGTH = 10;
const MAX_TEXT_LENGTH = 1000;

export interface DesignInputProps {
  onSubmit: (textPrompt: string, image?: File) => void;
  isLoading: boolean;
}

interface ValidationErrors {
  text?: string;
  image?: string;
}

export default function DesignInput({ onSubmit, isLoading }: DesignInputProps) {
  const [textPrompt, setTextPrompt] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [errors, setErrors] = useState<ValidationErrors>({});
  const [isDragOver, setIsDragOver] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const validateText = (text: string): string | undefined => {
    if (text.length < MIN_TEXT_LENGTH) {
      return `Description must be at least ${MIN_TEXT_LENGTH} characters (currently ${text.length})`;
    }
    if (text.length > MAX_TEXT_LENGTH) {
      return `Description must be at most ${MAX_TEXT_LENGTH} characters (currently ${text.length})`;
    }
    return undefined;
  };

  const validateFile = (file: File): string | undefined => {
    if (!ACCEPTED_TYPES.includes(file.type)) {
      return "Only JPEG, PNG, and WebP images are accepted";
    }
    if (file.size > MAX_FILE_SIZE) {
      return `File size must not exceed 10 MB (current: ${(file.size / (1024 * 1024)).toFixed(1)} MB)`;
    }
    return undefined;
  };

  const handleFileSelect = useCallback((file: File) => {
    const fileError = validateFile(file);
    if (fileError) {
      setErrors((prev) => ({ ...prev, image: fileError }));
      return;
    }
    setErrors((prev) => ({ ...prev, image: undefined }));
    setSelectedFile(file);

    const reader = new FileReader();
    reader.onload = (e) => setPreview(e.target?.result as string);
    reader.readAsDataURL(file);
  }, []);

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) handleFileSelect(file);
  };

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(true);
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(false);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(false);
    const file = e.dataTransfer.files[0];
    if (file) handleFileSelect(file);
  };

  const handleRemoveFile = () => {
    setSelectedFile(null);
    setPreview(null);
    setErrors((prev) => ({ ...prev, image: undefined }));
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();

    const textError = validateText(textPrompt);
    if (textError) {
      setErrors((prev) => ({ ...prev, text: textError }));
      return;
    }

    setErrors({});
    onSubmit(textPrompt, selectedFile ?? undefined);
  };

  return (
    <form onSubmit={handleSubmit} className="design-input">
      <div className="design-input__section">
        <label htmlFor="text-prompt" className="design-input__label">
          Describe your jewelry design
        </label>
        <textarea
          id="text-prompt"
          className={`design-input__textarea ${errors.text ? "design-input__textarea--error" : ""}`}
          value={textPrompt}
          onChange={(e) => {
            setTextPrompt(e.target.value);
            if (errors.text) setErrors((prev) => ({ ...prev, text: undefined }));
          }}
          placeholder="Describe the jewelry you'd like to create (e.g., an elegant gold ring with a central diamond and floral motifs)..."
          rows={4}
          maxLength={MAX_TEXT_LENGTH + 50}
          disabled={isLoading}
          aria-describedby="text-prompt-help"
        />
        <div className="design-input__meta" id="text-prompt-help">
          <span className="design-input__char-count">
            {textPrompt.length}/{MAX_TEXT_LENGTH}
          </span>
          {errors.text && (
            <span className="design-input__error" role="alert">
              {errors.text}
            </span>
          )}
        </div>
      </div>

      <div className="design-input__section">
        <label className="design-input__label">
          Reference image (optional)
        </label>
        <div
          className={`design-input__dropzone ${isDragOver ? "design-input__dropzone--active" : ""} ${errors.image ? "design-input__dropzone--error" : ""}`}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          aria-label="Upload reference image. Drag and drop or click to browse."
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") fileInputRef.current?.click();
          }}
        >
          {preview ? (
            <div className="design-input__preview">
              <img src={preview} alt="Selected reference" className="design-input__preview-img" />
              <button
                type="button"
                className="design-input__remove-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  handleRemoveFile();
                }}
                aria-label="Remove selected image"
              >
                ✕
              </button>
            </div>
          ) : (
            <div className="design-input__dropzone-content">
              <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
              <p>Drag &amp; drop a sketch or reference image</p>
              <p className="design-input__dropzone-hint">or click to browse</p>
              <p className="design-input__dropzone-formats">JPEG, PNG, WebP · Max 10 MB</p>
            </div>
          )}
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept=".jpg,.jpeg,.png,.webp"
          onChange={handleFileChange}
          hidden
          aria-hidden="true"
        />
        {errors.image && (
          <span className="design-input__error" role="alert">
            {errors.image}
          </span>
        )}
      </div>

      <button
        type="submit"
        className="design-input__submit"
        disabled={isLoading || textPrompt.length < MIN_TEXT_LENGTH}
      >
        {isLoading ? (
          <span className="design-input__loading">
            <span className="design-input__spinner" aria-hidden="true" />
            Generating designs…
          </span>
        ) : (
          "Generate Designs"
        )}
      </button>
    </form>
  );
}
