# Design Document: AI Jewelry Design Assistant

## Overview

The AI Jewelry Design Assistant is a demo-ready full-stack application enabling jewelry industry professionals to generate, customize, and evaluate jewelry designs using AI. The system combines AWS Bedrock (Amazon Titan Image Generator v2) for image generation tasks (design creation, material customization, accessory matching, resource identification) with Google Gemini 2.0 Flash (image generation model) for virtual try-on compositing.

The architecture follows a client-server model with a React frontend, FastAPI backend, AWS Cognito for authentication, DynamoDB for session persistence, and external APIs for live spot pricing. The backend orchestrates all AI model interactions and serves as the single gateway to external services.

### Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Backend Framework | FastAPI (Python) | Async support for concurrent AI calls, native Pydantic validation, fast prototyping |
| Frontend | React (Vite + TypeScript) | Component-driven UI, rich ecosystem for image galleries and comparisons |
| Image Generation | AWS Bedrock Titan Image Generator v2 | Text+image-to-image, variation generation, image conditioning support |
| Virtual Try-On | Gemini 2.0 Flash (image generation) | Multimodal input/output, image editing/compositing capabilities |
| Auth | AWS Cognito (public client) | Managed auth, JWT tokens, no server-side secret handling needed |
| Session Storage | DynamoDB | Serverless, TTL support, simple key-value access pattern |
| Pricing API | metals.dev API (primary), metals.live + exchange rate fallback | Free tier available, supports INR directly, multi-source fallback |
| Currency | INR (default) + USD only | Matches Indian jewelry market focus |

## Architecture

### System Architecture Diagram

```mermaid
graph TB
    subgraph "Frontend (React SPA)"
        UI[React App]
        AuthUI[Cognito Auth UI]
    end

    subgraph "Backend (FastAPI)"
        API[FastAPI Server]
        AuthMiddleware[Auth Middleware]
        DesignGen[Design Generator Service]
        MatCustom[Material Customizer Service]
        AccMatch[Accessory Matcher Service]
        ResIdent[Resource Identifier Service]
        CostEst[Cost Estimator Service]
        TryOn[Virtual Try-On Service]
        SessionMgr[Session Manager]
        PriceCache[Price Cache]
    end

    subgraph "AWS Services"
        Cognito[AWS Cognito]
        Bedrock[AWS Bedrock - Titan Image v2]
        DynamoDB[(DynamoDB)]
        S3[S3 - Image Storage]
    end

    subgraph "External Services"
        Gemini[Google Gemini 2.0 Flash]
        SpotAPI[Spot Price API - metals.dev]
        FallbackAPI[Fallback - metals.live + exchangerate-api]
    end

    UI --> API
    AuthUI --> Cognito
    API --> AuthMiddleware
    AuthMiddleware --> Cognito

    API --> DesignGen
    API --> MatCustom
    API --> AccMatch
    API --> ResIdent
    API --> CostEst
    API --> TryOn
    API --> SessionMgr

    DesignGen --> Bedrock
    MatCustom --> Bedrock
    AccMatch --> Bedrock
    ResIdent --> Bedrock
    TryOn --> Gemini

    SessionMgr --> DynamoDB
    CostEst --> PriceCache
    PriceCache --> SpotAPI
    PriceCache --> FallbackAPI

    DesignGen --> S3
    MatCustom --> S3
    AccMatch --> S3
    TryOn --> S3
```

### Request Flow

```mermaid
sequenceDiagram
    participant U as User (Browser)
    participant F as React Frontend
    participant A as FastAPI Backend
    participant C as AWS Cognito
    participant B as AWS Bedrock
    participant D as DynamoDB
    participant S as S3

    U->>F: Login
    F->>C: Authenticate (client_id only)
    C-->>F: JWT Tokens (id_token, access_token)
    F->>A: API Request + Bearer Token
    A->>C: Verify JWT
    C-->>A: User ID
    A->>B: Generate Images (Titan v2)
    B-->>A: Generated Images (base64)
    A->>S: Store Images
    S-->>A: Image URLs
    A->>D: Save to Session
    A-->>F: Response with Image URLs
    F-->>U: Display Gallery
```

## Components and Interfaces

### Backend Services

#### 1. Auth Middleware (`app/middleware/auth.py`)

Validates JWT tokens from Cognito on every protected request. Extracts `sub` (user ID) claim for session association.

```python
# Dependency injection for protected routes
async def get_current_user(authorization: str = Header(...)) -> str:
    """Validate Cognito JWT and return user_id (sub claim)."""
    token = authorization.replace("Bearer ", "")
    payload = verify_cognito_jwt(token)
    return payload["sub"]
```

#### 2. Design Generator Service (`app/services/design_generator.py`)

Accepts image (optional) + text prompt, invokes Bedrock Titan Image Generator v2 to produce exactly 4 design images.

**Interface:**
```python
class DesignRequest(BaseModel):
    text_prompt: str = Field(..., min_length=10, max_length=1000)
    image: Optional[UploadFile] = None  # JPEG, PNG, WebP, max 10MB

class DesignResponse(BaseModel):
    session_id: str
    designs: list[DesignImage]  # Always exactly 4 items
    
class DesignImage(BaseModel):
    image_id: str
    url: str  # S3 presigned URL
    thumbnail_url: str
    created_at: datetime
```

**Bedrock Invocation:** Uses `IMAGE_VARIATION` task type with the user's image as `conditionImage` and text as prompt. Generates 4 images at 512×512 minimum resolution.

#### 3. Material Customizer Service (`app/services/material_customizer.py`)

Takes an existing design image + target material, uses Bedrock with specific material-transformation prompts to re-render the design surface.

**Interface:**
```python
class MaterialType(str, Enum):
    YELLOW_GOLD = "yellow_gold"
    WHITE_GOLD = "white_gold"
    ROSE_GOLD = "rose_gold"
    SILVER = "silver"
    PLATINUM = "platinum"

class MaterialChangeRequest(BaseModel):
    design_image_id: str
    target_material: MaterialType

class MaterialChangeResponse(BaseModel):
    original_image_id: str
    new_image_id: str
    new_image_url: str
    material_applied: MaterialType
    version_history: list[str]  # All prior material versions
```

#### 4. Accessory Matcher Service (`app/services/accessory_matcher.py`)

Generates matching accessories based on a source jewelry piece. Supports uploaded images, system-generated designs, and pre-loaded sample gallery items.

**Interface:**
```python
class AccessoryType(str, Enum):
    RING = "ring"
    NOSE_RING = "nose_ring"
    EAR_BALI = "ear_bali"
    BANGLE = "bangle"
    NECKLACE = "necklace"
    PENDANT = "pendant"
    EARRING = "earring"

class AccessoryMatchRequest(BaseModel):
    source_image_id: Optional[str] = None  # From session
    source_upload: Optional[UploadFile] = None  # Direct upload
    sample_id: Optional[str] = None  # From sample gallery
    accessory_types: list[AccessoryType] = Field(..., min_length=1)

class AccessoryMatchResponse(BaseModel):
    source_image_id: str
    matches: dict[AccessoryType, list[DesignImage]]  # Min 2 per type
```

#### 5. Resource Identifier Service (`app/services/resource_identifier.py`)

Uses Bedrock's vision capability (Claude or Titan multimodal) to analyze a design image and identify materials, gems, and metals with confidence scores.

**Interface:**
```python
class ResourceType(str, Enum):
    METAL = "metal"
    GEMSTONE = "gemstone"
    DIAMOND = "diamond"

class IdentifiedResource(BaseModel):
    name: str  # e.g., "Yellow Gold", "Ruby", "Diamond"
    type: ResourceType
    confidence: float  # 0.0 to 1.0
    estimated_weight_grams: Optional[tuple[float, float]] = None  # Range for metals
    estimated_carat: Optional[tuple[float, float]] = None  # Range for gems
    is_unidentified: bool = False  # True if confidence < 0.7

class ResourceIdentificationResponse(BaseModel):
    design_image_id: str
    resources: list[IdentifiedResource]
    analysis_timestamp: datetime
```

#### 6. Cost Estimator Service (`app/services/cost_estimator.py`)

Fetches live spot prices from external API and calculates total estimated cost. Supports user-adjustable carat/volume parameters.

**Interface:**
```python
class Currency(str, Enum):
    INR = "INR"
    USD = "USD"

class CostEstimate(BaseModel):
    resource_name: str
    resource_type: ResourceType
    quantity: float  # grams or carats
    unit: str  # "gram" or "carat"
    price_per_unit: float
    subtotal: float
    price_available: bool

class CostEstimationResponse(BaseModel):
    design_image_id: str
    currency: Currency
    resources: list[CostEstimate]
    total_estimated_cost: float
    prices_last_updated: datetime
    prices_are_current: bool  # False if using cached/stale prices
    
class CostAdjustmentRequest(BaseModel):
    design_image_id: str
    resource_name: str
    new_quantity: float  # User-adjusted weight/carat
    currency: Currency = Currency.INR
```

#### 7. Virtual Try-On Service (`app/services/virtual_tryon.py`)

Uses Gemini 2.0 Flash image generation to composite selected jewelry onto a user's photo.

**Interface:**
```python
class TryOnRequest(BaseModel):
    jewelry_image_id: str
    user_photo: Optional[UploadFile] = None  # First upload
    reuse_photo: bool = False  # Use previously uploaded photo

class TryOnResponse(BaseModel):
    composite_image_url: str
    original_photo_url: str  # For side-by-side comparison
    jewelry_type_detected: str
    placement_body_part: str
```

#### 8. Session Manager (`app/services/session_manager.py`)

Manages DynamoDB session state per user. Stores design history, selections, and branching state.

**Interface:**
```python
class SessionItem(BaseModel):
    item_id: str
    item_type: str  # "design", "material_change", "accessory_match"
    image_url: str
    metadata: dict
    created_at: datetime
    is_selected: bool = False
    parent_id: Optional[str] = None  # For branching

class Session(BaseModel):
    user_id: str  # Cognito sub
    items: list[SessionItem]  # Max 50
    created_at: datetime
    ttl: int  # Unix timestamp, 24h from creation
    branches: dict[str, list[str]]  # parent_id -> [child_ids], max 10 per parent
```

### Frontend Components

```
src/
├── components/
│   ├── auth/
│   │   ├── LoginForm.tsx
│   │   └── AuthProvider.tsx
│   ├── design/
│   │   ├── DesignInput.tsx         # Upload + text input
│   │   ├── DesignGallery.tsx       # 4-image grid display
│   │   └── DesignSelector.tsx      # Select/approve designs
│   ├── material/
│   │   ├── MaterialPicker.tsx      # Material selection buttons
│   │   └── MaterialPreview.tsx     # Before/after comparison
│   ├── accessory/
│   │   ├── AccessoryTypeSelector.tsx
│   │   ├── SampleGallery.tsx       # Pre-loaded samples
│   │   └── AccessoryResults.tsx
│   ├── resource/
│   │   ├── ResourceBreakdown.tsx   # Materials list with confidence
│   │   └── ManualResourceInput.tsx # For unidentified materials
│   ├── cost/
│   │   ├── CostEstimate.tsx        # Price display
│   │   ├── CostAdjuster.tsx        # Carat/weight sliders
│   │   └── CurrencyToggle.tsx      # INR/USD switch
│   ├── tryon/
│   │   ├── PhotoUpload.tsx
│   │   ├── TryOnResult.tsx
│   │   └── SideBySide.tsx          # Comparison view
│   └── session/
│       ├── SessionHistory.tsx
│       └── BranchExplorer.tsx
├── hooks/
│   ├── useAuth.ts
│   ├── useDesignSession.ts
│   └── useSpotPrices.ts
├── services/
│   └── api.ts                      # Axios/fetch wrapper
└── types/
    └── index.ts                    # Shared TypeScript types
```

### API Design

#### Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/login` | Authenticate via Cognito |
| POST | `/api/v1/auth/logout` | Invalidate session |
| POST | `/api/v1/designs/generate` | Generate 4 designs from input |
| POST | `/api/v1/designs/{id}/material` | Apply material change |
| GET | `/api/v1/designs/{id}/history` | Get material version history |
| POST | `/api/v1/accessories/match` | Generate matching accessories |
| GET | `/api/v1/accessories/samples` | Get sample gallery |
| POST | `/api/v1/resources/identify` | Identify materials in design |
| POST | `/api/v1/resources/{id}/manual` | Manually specify resource |
| GET | `/api/v1/cost/estimate/{design_id}` | Get cost estimate |
| PUT | `/api/v1/cost/adjust` | Adjust quantity and recalculate |
| GET | `/api/v1/cost/currency/{currency}` | Toggle currency |
| POST | `/api/v1/tryon/generate` | Generate virtual try-on |
| GET | `/api/v1/session` | Get current session |
| POST | `/api/v1/session/select/{item_id}` | Mark design as selected |
| POST | `/api/v1/session/branch/{item_id}` | Create branch from item |

#### Error Response Format

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable error message",
    "details": {
      "field": "text_prompt",
      "reason": "Text description must be between 10 and 1000 characters",
      "suggestion": "Add more detail about the desired jewelry style and materials"
    }
  }
}
```

## Data Models

### DynamoDB Table: `jewelry-design-sessions`

**Primary Key:** `PK` (Partition Key) = `USER#{cognito_user_id}`  
**Sort Key:** `SK` = `SESSION#{session_id}#ITEM#{item_id}`

| Attribute | Type | Description |
|-----------|------|-------------|
| PK | String | `USER#{user_id}` |
| SK | String | `SESSION#{session_id}#ITEM#{item_id}` |
| item_type | String | `design`, `material_change`, `accessory_match`, `resource_id`, `tryon` |
| image_url | String | S3 presigned URL or key |
| metadata | Map | Type-specific data (prompt, material, accessories, etc.) |
| is_selected | Boolean | Whether user approved this design |
| parent_id | String | Parent item for branching |
| branch_count | Number | Number of branches from this item (max 10) |
| created_at | String | ISO 8601 timestamp |
| ttl | Number | Unix timestamp, 24h from session creation |
| GSI1PK | String | `SESSION#{session_id}` (for querying all items in a session) |
| GSI1SK | String | `CREATED#{timestamp}` (for ordering) |

**GSI1:** Global Secondary Index for querying session items by creation time.

### DynamoDB Table: `jewelry-price-cache`

**Primary Key:** `PK` = `PRICE#{material_name}`

| Attribute | Type | Description |
|-----------|------|-------------|
| PK | String | `PRICE#{material_name}` (e.g., `PRICE#gold_24k`) |
| price_per_gram_inr | Number | Current price in INR per gram |
| price_per_gram_usd | Number | Current price in USD per gram |
| source | String | API source used |
| fetched_at | String | ISO 8601 timestamp |
| ttl | Number | 5-minute expiry for auto-refresh |

### S3 Bucket Structure

```
jewelry-designs-{account_id}/
├── users/{user_id}/
│   ├── uploads/          # User-uploaded images
│   │   ├── {uuid}.jpg
│   │   └── ...
│   ├── designs/          # Generated designs
│   │   ├── {uuid}.png
│   │   └── ...
│   ├── materials/        # Material customization outputs
│   │   └── ...
│   ├── accessories/      # Accessory match outputs
│   │   └── ...
│   └── tryon/           # Virtual try-on composites
│       └── ...
└── samples/             # Pre-loaded sample gallery
    ├── necklace_01.jpg
    ├── ring_01.jpg
    └── ...
```

### Pydantic Models for Bedrock Invocation

```python
class BedrockImageRequest(BaseModel):
    """Titan Image Generator v2 request structure."""
    taskType: str  # TEXT_IMAGE, IMAGE_VARIATION, INPAINTING
    textToImageParams: Optional[dict] = None
    imageVariationParams: Optional[dict] = None
    imageGenerationConfig: dict = {
        "numberOfImages": 4,
        "height": 512,
        "width": 512,
        "cfgScale": 8.0,
    }

class GeminiTryOnRequest(BaseModel):
    """Gemini 2.0 Flash image generation request."""
    model: str = "gemini-2.0-flash-preview-image-generation"
    contents: list[dict]  # Multimodal: text instruction + images
    generationConfig: dict = {
        "responseModalities": ["TEXT", "IMAGE"],
    }
```



## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Image generation always produces exactly 4 results at minimum resolution

*For any* valid design generation request (text-only or text+image), the Design Generator SHALL construct a Bedrock request specifying exactly `numberOfImages=4` with `height >= 512` and `width >= 512`, and the response parser SHALL return exactly 4 `DesignImage` objects regardless of input content.

**Validates: Requirements 1.1, 1.3, 1.5, 3.5**

### Property 2: Image upload validation rejects all invalid inputs

*For any* uploaded file, if the content type is not in `{image/jpeg, image/png, image/webp}` OR the file size exceeds 10 MB OR the image resolution is below 500×500 pixels, the validator SHALL reject the upload and return an error message specifying the constraint that was violated.

**Validates: Requirements 1.7, 3.7, 6.8, 6.10**

### Property 3: Text prompt validation enforces length bounds

*For any* text string, if the length is less than 10 characters or greater than 1000 characters, the validator SHALL reject the input. For any text string with length in [10, 1000], the validator SHALL accept the input.

**Validates: Requirements 1.8**

### Property 4: Design generation errors include reason and suggestion

*For any* Bedrock error response (timeout, content filter, invalid input, service error), the error mapper SHALL produce a response containing a non-empty `reason` string AND at least one non-empty `suggestion` string.

**Validates: Requirements 1.6**

### Property 5: Material failure response includes alternatives

*For any* failed material customization attempt on a valid design, the error response SHALL contain at least 2 alternative `MaterialType` values from the supported list, each different from the originally requested material.

**Validates: Requirements 2.4**

### Property 6: Material version history is append-only and complete

*For any* design that undergoes a sequence of N material changes, the `version_history` SHALL contain exactly N+1 entries (the original plus one for each change), and each entry SHALL reference a valid, accessible image. No entry SHALL be removed or overwritten by subsequent changes.

**Validates: Requirements 2.5**

### Property 7: Accessory matching returns minimum results per type

*For any* accessory match request with a valid source (upload, system-generated, or sample) and a non-empty list of K accessory types, the response SHALL contain at least 2 `DesignImage` objects for each of the K requested accessory types.

**Validates: Requirements 3.1, 3.2**

### Property 8: Accessory style identification allows exactly 3 retries

*For any* sequence of style identification failures, the system SHALL allow the user to retry up to 3 times. On the 4th failure, the system SHALL return a terminal error message indicating the request cannot be processed.

**Validates: Requirements 3.6**

### Property 9: Resource categorization assigns correct measurement fields

*For any* `IdentifiedResource` returned by the Resource Identifier, if `type` is `METAL` then `estimated_weight_grams` SHALL be a non-None tuple of two positive floats (min, max) where min <= max. If `type` is `GEMSTONE` or `DIAMOND` then `estimated_carat` SHALL be a non-None tuple of two positive floats (min, max) where min <= max.

**Validates: Requirements 4.2**

### Property 10: Confidence threshold determines identification status

*For any* `IdentifiedResource`, `is_unidentified` SHALL be `True` if and only if `confidence < 0.7`. Equivalently: `is_unidentified == (confidence < 0.7)`.

**Validates: Requirements 4.4**

### Property 11: Cost calculation is the sum of available resource subtotals

*For any* set of identified resources with associated spot prices, `total_estimated_cost` SHALL equal the sum of `quantity × price_per_unit` for all resources where `price_available` is `True`. Resources where `price_available` is `False` SHALL be excluded from the total.

**Validates: Requirements 5.1, 5.2, 5.5**

### Property 12: Spot price fallback preserves staleness indicator

*For any* cost estimation request where the Spot Price API is unavailable, the response SHALL have `prices_are_current = False` AND `prices_last_updated` SHALL be a valid past timestamp representing when prices were last successfully fetched.

**Validates: Requirements 5.4**

### Property 13: Currency conversion round-trip preserves value

*For any* cost value in INR and a known USD/INR exchange rate, converting from INR to USD and back to INR SHALL produce a value within ±0.01 of the original value (floating-point tolerance).

**Validates: Requirements 5.8**

### Property 14: Virtual try-on photo reuse across designs

*For any* session where a user has uploaded a photo for virtual try-on, subsequent try-on requests with `reuse_photo=True` SHALL succeed without requiring a new file upload and SHALL use the same stored photo.

**Validates: Requirements 6.9**

### Property 15: Session item count never exceeds 50

*For any* design session, the total number of items (designs, material changes, accessory matches) SHALL never exceed 50. Attempts to add items beyond 50 SHALL be rejected with an appropriate error.

**Validates: Requirements 7.2**

### Property 16: Session TTL is always 24 hours from creation

*For any* newly created session, the `ttl` value SHALL equal `floor(created_at_unix_timestamp) + 86400`.

**Validates: Requirements 7.3**

### Property 17: Design selection is idempotent and persistent

*For any* session item, after calling the select operation, querying that item SHALL show `is_selected = True`. Selecting an already-selected item SHALL leave the state unchanged (idempotent).

**Validates: Requirements 7.4**

### Property 18: Branching limit is enforced per parent

*For any* session item, the system SHALL allow creating up to 10 branches from that item. Attempting to create an 11th branch SHALL be rejected with an error indicating the branching limit has been reached.

**Validates: Requirements 7.5**

### Property 19: JWT sub claim maps to session partition key

*For any* valid Cognito JWT token, the `sub` claim value extracted by the auth middleware SHALL be used verbatim as the user identifier in the DynamoDB partition key (`USER#{sub}`).

**Validates: Requirements 8.3**

## Error Handling

### Error Categories and Response Strategy

| Category | HTTP Status | Handling Strategy |
|----------|-------------|-------------------|
| Validation Error | 400 | Return specific field errors with suggestions |
| Authentication Error | 401 | Generic "invalid credentials" (no field-specific info) |
| Authorization Error | 403 | Session ownership mismatch |
| Not Found | 404 | Design/session item doesn't exist |
| Timeout | 408 | AI model took too long; offer retry |
| Conflict | 409 | Branch limit exceeded, session item limit exceeded |
| Payload Too Large | 413 | File exceeds 10 MB |
| Unsupported Media Type | 415 | Invalid image format |
| Service Unavailable | 503 | Bedrock, Gemini, or Spot Price API down |

### Error Handling by Service

**Design Generator:**
- Bedrock timeout (>30s) → 408 with retry suggestion
- Content filter triggered → 400 with prompt refinement suggestion
- Invalid image input (corrupt file) → 400 with re-upload suggestion

**Material Customizer:**
- Material application failure → 400 with 2+ alternative materials
- Bedrock timeout (>15s) → 408 with retry

**Accessory Matcher:**
- Style identification failure → 400 with retry allowance (up to 3x)
- All retries exhausted → 400 with terminal message

**Resource Identifier:**
- Analysis timeout (>20s) → 408 with retry or manual input option
- Low confidence (<70%) → 200 with `is_unidentified=True` and manual input prompt

**Cost Estimator:**
- Spot API unavailable → 200 with cached prices + `prices_are_current=False`
- Material price not found → 200 with `price_available=False` for that material
- Exchange rate API failure → Use last known rate with warning

**Virtual Try-On:**
- Multiple people detected → 400 with crop suggestion
- Body part not detected → 400 with body part name and photo guidance
- Resolution too low (<500×500) → 400 with minimum resolution requirement
- Gemini timeout (>20s) → 408 with retry

**Session Manager:**
- Session expired (TTL) → 410 Gone with "start new session" message
- Item limit reached (50) → 409 Conflict with limit info
- Branch limit reached (10) → 409 Conflict with branching limit info

### Graceful Degradation

```python
class ServiceDegradation:
    """Fallback strategies when services are partially available."""
    
    # Spot Price API failure: use cached prices
    PRICE_CACHE_TTL_SECONDS = 300  # 5 minutes fresh cache
    PRICE_STALE_MAX_HOURS = 24  # Show stale prices up to 24h old
    
    # Bedrock throttling: retry with exponential backoff
    BEDROCK_MAX_RETRIES = 3
    BEDROCK_BACKOFF_BASE = 2  # seconds
    
    # Gemini failure: inform user, don't block other features
    GEMINI_INDEPENDENT = True  # Try-on failure doesn't affect other workflows
```

## Testing Strategy

### Testing Pyramid

```
┌─────────────────────┐
│   E2E Tests (few)   │  Full workflow: login → generate → customize → estimate
├─────────────────────┤
│  Integration Tests  │  Service → Bedrock/Gemini/DynamoDB (mocked externals)
├─────────────────────┤
│  Property Tests     │  Universal invariants (100+ iterations each)
├─────────────────────┤
│  Unit Tests         │  Validators, parsers, calculators, error mappers
└─────────────────────┘
```

### Property-Based Testing Configuration

**Library:** [Hypothesis](https://hypothesis.readthedocs.io/) (Python)

**Configuration:**
- Minimum 100 examples per property test
- `@settings(max_examples=200, deadline=None)` for AI-related tests with mocks
- Custom strategies for domain types (MaterialType, AccessoryType, IdentifiedResource)

**Tag Format:** Each property test is tagged with a comment referencing the design property:
```python
# Feature: ai-jewelry-design-assistant, Property 1: Image generation always produces exactly 4 results at minimum resolution
```

### Test Categories

**Property Tests (19 properties):**
- Input validation (text length, file format, file size, resolution)
- Output invariants (exactly 4 images, ≥512×512, ≥2 accessories per type)
- Cost calculation correctness (sum of subtotals, exclusion of unavailable prices)
- Currency conversion round-trip
- Session invariants (max 50 items, TTL=24h, max 10 branches, selection idempotence)
- Error response structure (reasons, suggestions, alternatives)
- Material version history append-only property
- Confidence threshold mapping
- Resource categorization field correctness

**Unit Tests:**
- Enum completeness (MaterialType has 5 values, AccessoryType has 7, Currency has 2)
- Prompt template construction (text priority over image)
- Error message content (no credential-specific info in auth errors)
- Default currency is INR
- JWT sub extraction

**Integration Tests (with mocked externals):**
- Bedrock request/response cycle for each service
- Gemini try-on request/response cycle
- DynamoDB session CRUD operations
- Spot price API fetch with fallback
- Cognito token verification

**E2E Tests:**
- Full design workflow: login → generate → select material → match accessories → identify resources → estimate cost → try on
- Session expiry and new session creation
- Photo reuse across multiple try-on requests

### Test Infrastructure

```python
# conftest.py - Shared fixtures
@pytest.fixture
def mock_bedrock_client():
    """Mock Bedrock client returning valid image responses."""
    ...

@pytest.fixture
def mock_gemini_client():
    """Mock Gemini client returning valid composite images."""
    ...

@pytest.fixture
def dynamodb_table():
    """Local DynamoDB table (moto) for session tests."""
    ...

@pytest.fixture
def sample_gallery():
    """Pre-loaded sample images for accessory matching tests."""
    ...
```

### Custom Hypothesis Strategies

```python
from hypothesis import strategies as st

# Valid text prompts: 10-1000 characters
valid_text_prompt = st.text(min_size=10, max_size=1000, alphabet=st.characters(whitelist_categories=('L', 'N', 'P', 'Z')))

# Invalid text prompts: too short or too long
invalid_text_prompt = st.one_of(
    st.text(max_size=9),
    st.text(min_size=1001, max_size=2000)
)

# Material types
material_type = st.sampled_from(list(MaterialType))

# Identified resources with varying confidence
identified_resource = st.builds(
    IdentifiedResource,
    name=st.text(min_size=1, max_size=50),
    type=st.sampled_from(list(ResourceType)),
    confidence=st.floats(min_value=0.0, max_value=1.0),
    estimated_weight_grams=st.tuples(st.floats(min_value=0.1, max_value=100), st.floats(min_value=0.1, max_value=100)).map(lambda t: (min(t), max(t))),
    estimated_carat=st.tuples(st.floats(min_value=0.01, max_value=50), st.floats(min_value=0.01, max_value=50)).map(lambda t: (min(t), max(t))),
)

# Cost estimation inputs
cost_resources = st.lists(
    st.fixed_dictionaries({
        'quantity': st.floats(min_value=0.01, max_value=1000),
        'price_per_unit': st.floats(min_value=0.01, max_value=100000),
        'price_available': st.booleans(),
    }),
    min_size=1, max_size=20
)
```
