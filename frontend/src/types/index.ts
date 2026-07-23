// Shared TypeScript interfaces matching backend Pydantic models

// ============================================================
// Enums (as const objects for erasableSyntaxOnly compatibility)
// ============================================================

export const MaterialType = {
  YELLOW_GOLD: "yellow_gold",
  WHITE_GOLD: "white_gold",
  ROSE_GOLD: "rose_gold",
  SILVER: "silver",
  PLATINUM: "platinum",
} as const;

export type MaterialType =
  (typeof MaterialType)[keyof typeof MaterialType];

export const AccessoryType = {
  RING: "ring",
  NOSE_RING: "nose_ring",
  EAR_BALI: "ear_bali",
  BANGLE: "bangle",
  NECKLACE: "necklace",
  PENDANT: "pendant",
  EARRING: "earring",
} as const;

export type AccessoryType =
  (typeof AccessoryType)[keyof typeof AccessoryType];

export const ResourceType = {
  METAL: "metal",
  GEMSTONE: "gemstone",
  DIAMOND: "diamond",
} as const;

export type ResourceType =
  (typeof ResourceType)[keyof typeof ResourceType];

export const Currency = {
  INR: "INR",
  USD: "USD",
} as const;

export type Currency = (typeof Currency)[keyof typeof Currency];

// ============================================================
// Design Models
// ============================================================

export interface DesignImage {
  image_id: string;
  url: string;
  thumbnail_url: string;
  created_at: string;
}

export interface DesignRequest {
  text_prompt: string;
  image?: File;
}

export interface DesignResponse {
  session_id: string;
  designs: DesignImage[];
}

// ============================================================
// Material Models
// ============================================================

export interface MaterialChangeRequest {
  design_image_id: string;
  target_material: MaterialType;
}

export interface MaterialChangeResponse {
  original_image_id: string;
  new_image_id: string;
  new_image_url: string;
  material_applied: MaterialType;
  version_history: string[];
}

// ============================================================
// Accessory Models
// ============================================================

export interface AccessoryMatchRequest {
  source_image_id?: string;
  source_upload?: File;
  sample_id?: string;
  accessory_types: AccessoryType[];
}

export interface AccessoryMatchResponse {
  source_image_id: string;
  matches: Record<AccessoryType, DesignImage[]>;
}

// ============================================================
// Resource Models
// ============================================================

export interface IdentifiedResource {
  name: string;
  type: ResourceType;
  confidence: number;
  estimated_weight_grams: [number, number] | null;
  estimated_carat: [number, number] | null;
  is_unidentified: boolean;
}

export interface ResourceIdentificationResponse {
  design_image_id: string;
  resources: IdentifiedResource[];
  analysis_timestamp: string;
}

// ============================================================
// Cost Models
// ============================================================

export interface CostEstimate {
  resource_name: string;
  resource_type: ResourceType;
  quantity: number;
  unit: string;
  price_per_unit: number;
  subtotal: number;
  price_available: boolean;
}

export interface CostEstimationResponse {
  design_image_id: string;
  currency: Currency;
  resources: CostEstimate[];
  total_estimated_cost: number;
  prices_last_updated: string;
  prices_are_current: boolean;
}

export interface CostAdjustmentRequest {
  design_image_id: string;
  resource_name: string;
  new_quantity: number;
  currency: Currency;
}

// ============================================================
// Virtual Try-On Models
// ============================================================

export interface TryOnRequest {
  jewelry_image_id: string;
  user_photo?: File;
  reuse_photo: boolean;
}

export interface TryOnResponse {
  composite_image_url: string;
  original_photo_url: string;
  jewelry_type_detected: string;
  placement_body_part: string;
}

// ============================================================
// Session Models
// ============================================================

export interface SessionItem {
  item_id: string;
  item_type: string;
  image_url: string;
  metadata: Record<string, unknown>;
  created_at: string;
  is_selected: boolean;
  parent_id: string | null;
}

export interface Session {
  user_id: string;
  items: SessionItem[];
  created_at: string;
  ttl: number;
  branches: Record<string, string[]>;
}

// ============================================================
// Error Models
// ============================================================

export interface ErrorDetail {
  field?: string;
  reason: string;
  suggestion?: string;
}

export interface ErrorResponse {
  error: {
    code: string;
    message: string;
    details?: ErrorDetail;
  };
}

// ============================================================
// Auth Models
// ============================================================

export interface LoginRequest {
  username: string;
  password: string;
}

export interface AuthTokens {
  id_token: string;
  access_token: string;
  refresh_token?: string;
}

export interface AuthUser {
  user_id: string;
  username: string;
}
