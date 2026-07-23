# Implementation Plan: AI Jewelry Design Assistant

## Overview

This plan implements the AI Jewelry Design Assistant as a full-stack application with a FastAPI (Python) backend and React (Vite + TypeScript) frontend. Tasks follow a logical build order: infrastructure and foundations first, then core backend services, then integration and wiring, then frontend components, and finally property-based testing and integration tests.

## Tasks

- [x] 1. Set up project structure and core interfaces
  - [x] 1.1 Create backend project structure with FastAPI
    - Initialize Python project with `pyproject.toml` (FastAPI, Pydantic, boto3, google-generativeai, httpx, pytest, hypothesis)
    - Create directory structure: `app/`, `app/middleware/`, `app/services/`, `app/models/`, `app/routers/`, `app/config/`, `tests/`
    - Create `app/main.py` with FastAPI app initialization, CORS middleware, and router includes
    - Create `app/config/settings.py` with Pydantic Settings for AWS, Gemini, and API configuration
    - _Requirements: 8.1_

  - [x] 1.2 Define Pydantic data models and enums
    - Create `app/models/enums.py` with `MaterialType`, `AccessoryType`, `ResourceType`, `Currency` enums
    - Create `app/models/design.py` with `DesignRequest`, `DesignResponse`, `DesignImage` models
    - Create `app/models/material.py` with `MaterialChangeRequest`, `MaterialChangeResponse` models
    - Create `app/models/accessory.py` with `AccessoryMatchRequest`, `AccessoryMatchResponse` models
    - Create `app/models/resource.py` with `IdentifiedResource`, `ResourceIdentificationResponse` models
    - Create `app/models/cost.py` with `CostEstimate`, `CostEstimationResponse`, `CostAdjustmentRequest` models
    - Create `app/models/tryon.py` with `TryOnRequest`, `TryOnResponse` models
    - Create `app/models/session.py` with `SessionItem`, `Session` models
    - Create `app/models/errors.py` with `ErrorResponse`, `ErrorDetail` models
    - _Requirements: 1.1–1.8, 2.1–2.6, 3.1–3.7, 4.1–4.5, 5.1–5.8, 6.1–6.10, 7.1–7.6_

  - [x] 1.3 Create frontend project structure with Vite + React + TypeScript
    - Initialize Vite project with React and TypeScript template in `frontend/`
    - Install dependencies: `axios`, `react-router-dom`, `amazon-cognito-identity-js`
    - Create directory structure: `src/components/`, `src/hooks/`, `src/services/`, `src/types/`
    - Create `src/types/index.ts` with all shared TypeScript interfaces matching backend models
    - Create `src/services/api.ts` with Axios instance and auth interceptor
    - _Requirements: 1.5, 8.1_

- [x] 2. Implement authentication layer
  - [x] 2.1 Implement Cognito JWT auth middleware
    - Create `app/middleware/auth.py` with `get_current_user` dependency
    - Implement JWT verification against Cognito JWKS endpoint (fetch and cache public keys)
    - Extract `sub` claim as user_id for session association
    - Return 401 for invalid/expired tokens with generic error (no field-specific info)
    - Return 503 if Cognito is unreachable
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_

  - [x] 2.2 Create auth router with login/logout endpoints
    - Create `app/routers/auth.py` with `POST /api/v1/auth/login` and `POST /api/v1/auth/logout`
    - Login endpoint initiates Cognito authentication flow (public client, no secret)
    - Logout endpoint invalidates session token
    - _Requirements: 8.1, 8.2, 8.6_

  - [ ]* 2.3 Write unit tests for auth middleware
    - Test valid JWT verification and sub extraction
    - Test expired token rejection (401)
    - Test malformed token rejection (401)
    - Test generic error message (no credential-specific info)
    - _Requirements: 8.3, 8.4_

- [x] 3. Implement session management
  - [x] 3.1 Implement DynamoDB session manager service
    - Create `app/services/session_manager.py` with `SessionManager` class
    - Implement `create_session`, `add_item`, `get_session`, `select_item`, `create_branch` methods
    - Use `USER#{cognito_user_id}` as partition key, `SESSION#{session_id}#ITEM#{item_id}` as sort key
    - Enforce max 50 items per session (reject with 409 Conflict)
    - Enforce max 10 branches per parent (reject with 409 Conflict)
    - Set TTL to `created_at + 86400` seconds (24 hours)
    - Implement GSI1 for querying session items by creation time
    - Handle expired sessions with 410 Gone response
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_

  - [x] 3.2 Create session router endpoints
    - Create `app/routers/session.py` with endpoints:
      - `GET /api/v1/session` - get current session
      - `POST /api/v1/session/select/{item_id}` - mark design as selected (idempotent)
      - `POST /api/v1/session/branch/{item_id}` - create branch from item
    - All endpoints require authenticated user
    - _Requirements: 7.4, 7.5_

  - [ ]* 3.3 Write property tests for session management
    - **Property 15: Session item count never exceeds 50**
    - **Property 16: Session TTL is always 24 hours from creation**
    - **Property 17: Design selection is idempotent and persistent**
    - **Property 18: Branching limit is enforced per parent**
    - **Property 19: JWT sub claim maps to session partition key**
    - **Validates: Requirements 7.2, 7.3, 7.4, 7.5, 8.3**

- [x] 4. Implement S3 image storage service
  - [x] 4.1 Create S3 storage service
    - Create `app/services/storage.py` with `S3StorageService` class
    - Implement `upload_image(user_id, category, image_bytes)` → returns S3 key
    - Implement `get_presigned_url(key)` → returns time-limited presigned URL
    - Implement `generate_thumbnail(image_bytes)` → returns resized thumbnail bytes
    - Organize bucket structure: `users/{user_id}/{category}/{uuid}.png`
    - Support categories: `uploads`, `designs`, `materials`, `accessories`, `tryon`
    - _Requirements: 1.5, 3.5_

- [x] 5. Checkpoint - Foundation verification
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement design generation service
  - [x] 6.1 Implement Bedrock client wrapper
    - Create `app/services/bedrock_client.py` with `BedrockImageClient` class
    - Implement `invoke_titan_image(task_type, params, config)` method
    - Handle request construction for `TEXT_IMAGE` and `IMAGE_VARIATION` task types
    - Implement exponential backoff retry (max 3 retries, base 2s)
    - Handle timeout (30s), content filter, and service errors
    - Parse response to extract base64 images
    - _Requirements: 1.1, 1.2, 1.3_

  - [x] 6.2 Implement design generator service
    - Create `app/services/design_generator.py` with `DesignGeneratorService` class
    - Implement `generate_designs(text_prompt, image=None)` method
    - Construct Bedrock request: `numberOfImages=4`, `height=512`, `width=512`, `cfgScale=8.0`
    - When image provided: use `IMAGE_VARIATION` with image as `conditionImage`
    - When text-only: use `TEXT_IMAGE` task type
    - Text always takes priority over image for intent (text is primary modifier)
    - Upload all 4 generated images to S3, save to session
    - Return exactly 4 `DesignImage` objects with presigned URLs
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

  - [x] 6.3 Implement image upload validator
    - Create `app/services/validators.py` with `validate_image_upload(file)` function
    - Validate content type is in `{image/jpeg, image/png, image/webp}`
    - Validate file size ≤ 10 MB
    - Validate image resolution ≥ 500×500 pixels
    - Return specific error message indicating which constraint was violated
    - _Requirements: 1.7, 3.7, 6.8, 6.10_

  - [x] 6.4 Implement text prompt validator
    - Add `validate_text_prompt(text)` to `app/services/validators.py`
    - Reject if length < 10 characters or > 1000 characters
    - Return error with acceptable length range
    - _Requirements: 1.8_

  - [x] 6.5 Implement error mapper for Bedrock responses
    - Create `app/services/error_mapper.py` with `map_bedrock_error(error)` function
    - Map timeout → reason + retry suggestion
    - Map content filter → reason + prompt refinement suggestion
    - Map invalid input → reason + re-upload suggestion
    - Map service error → reason + retry later suggestion
    - Every error response must have non-empty `reason` and at least one `suggestion`
    - _Requirements: 1.6_

  - [x] 6.6 Create design generation router
    - Create `app/routers/designs.py` with `POST /api/v1/designs/generate` endpoint
    - Accept multipart form data (text_prompt + optional image file)
    - Apply image and text validators
    - Call design generator service
    - Return `DesignResponse` with session_id and 4 design images
    - _Requirements: 1.1, 1.2, 1.3, 1.5_

  - [ ]* 6.7 Write property tests for design generation
    - **Property 1: Image generation always produces exactly 4 results at minimum resolution**
    - **Property 2: Image upload validation rejects all invalid inputs**
    - **Property 3: Text prompt validation enforces length bounds**
    - **Property 4: Design generation errors include reason and suggestion**
    - **Validates: Requirements 1.1, 1.3, 1.5, 1.6, 1.7, 1.8, 3.7, 6.8, 6.10**

- [x] 7. Implement material customization service
  - [x] 7.1 Implement material customizer service
    - Create `app/services/material_customizer.py` with `MaterialCustomizerService` class
    - Implement `apply_material(design_image_id, target_material)` method
    - Retrieve original design image from S3
    - Construct Bedrock request with material-specific prompt (surface-only change)
    - Generate new image with target material appearance
    - Upload result to S3, save to session with `parent_id` reference
    - Maintain version history (append-only): original + all material changes
    - Handle failure by suggesting 2+ alternative materials
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

  - [x] 7.2 Create material customization router
    - Create `app/routers/materials.py` with endpoints:
      - `POST /api/v1/designs/{id}/material` - apply material change
      - `GET /api/v1/designs/{id}/history` - get material version history
    - Apply 15s timeout for material generation
    - _Requirements: 2.1, 2.5_

  - [ ]* 7.3 Write property tests for material customization
    - **Property 5: Material failure response includes alternatives**
    - **Property 6: Material version history is append-only and complete**
    - **Validates: Requirements 2.4, 2.5**

- [x] 8. Implement accessory matching service
  - [x] 8.1 Implement accessory matcher service
    - Create `app/services/accessory_matcher.py` with `AccessoryMatcherService` class
    - Implement `match_accessories(source_image_id, source_upload, sample_id, accessory_types)` method
    - Accept source from 3 sources: session image, direct upload, or sample gallery
    - Generate at least 2 design images per requested accessory type via Bedrock
    - Use type-specific prompts for each accessory (ring, nose ring, ear bali, bangle, necklace, pendant, earring)
    - Upload results to S3, save to session
    - Implement retry logic: allow up to 3 retries on style identification failure, terminal error on 4th
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

  - [x] 8.2 Create sample gallery management
    - Create `app/services/sample_gallery.py` with `SampleGalleryService` class
    - Implement `get_samples()` method returning pre-loaded sample images from `samples/` S3 prefix
    - Return sample metadata (id, image_url, jewelry_type)
    - _Requirements: 3.3_

  - [x] 8.3 Create accessory matching router
    - Create `app/routers/accessories.py` with endpoints:
      - `POST /api/v1/accessories/match` - generate matching accessories
      - `GET /api/v1/accessories/samples` - get sample gallery
    - Accept multipart form with optional image upload
    - _Requirements: 3.1, 3.2, 3.3_

  - [ ]* 8.4 Write property tests for accessory matching
    - **Property 7: Accessory matching returns minimum results per type**
    - **Property 8: Accessory style identification allows exactly 3 retries**
    - **Validates: Requirements 3.1, 3.2, 3.6**

- [x] 9. Implement resource identification service
  - [x] 9.1 Implement resource identifier service
    - Create `app/services/resource_identifier.py` with `ResourceIdentifierService` class
    - Implement `identify_resources(design_image_id)` method
    - Invoke Bedrock vision model to analyze design image
    - Parse response into `IdentifiedResource` objects with confidence scores
    - For metals: set `estimated_weight_grams` as (min, max) tuple
    - For gemstones/diamonds: set `estimated_carat` as (min, max) tuple
    - Mark resources with confidence < 0.7 as `is_unidentified=True`
    - Enforce 20s timeout with retry/manual-input fallback
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [x] 9.2 Create resource identification router
    - Create `app/routers/resources.py` with endpoints:
      - `POST /api/v1/resources/identify` - identify materials in design
      - `POST /api/v1/resources/{id}/manual` - manually specify resource
    - Return resource breakdown alongside design reference
    - _Requirements: 4.1, 4.3, 4.4_

  - [ ]* 9.3 Write property tests for resource identification
    - **Property 9: Resource categorization assigns correct measurement fields**
    - **Property 10: Confidence threshold determines identification status**
    - **Validates: Requirements 4.2, 4.4**

- [x] 10. Implement cost estimation service
  - [x] 10.1 Implement spot price fetcher with cache and fallback
    - Create `app/services/price_service.py` with `PriceService` class
    - Implement `fetch_prices()` from metals.dev API (primary source)
    - Implement fallback to metals.live + exchangerate-api on primary failure
    - Cache prices in DynamoDB `jewelry-price-cache` table with 5-minute TTL
    - Track `fetched_at` timestamp and `source` for staleness indication
    - Allow stale prices up to 24 hours old
    - Support INR and USD prices
    - _Requirements: 5.1, 5.3, 5.4, 5.6, 5.7_

  - [x] 10.2 Implement cost estimator service
    - Create `app/services/cost_estimator.py` with `CostEstimatorService` class
    - Implement `estimate_cost(design_image_id, currency)` method
    - Calculate: `total = sum(quantity × price_per_unit)` for resources where `price_available=True`
    - Exclude unavailable prices from total
    - Set `prices_are_current=False` when using cached/stale prices
    - Implement `adjust_cost(resource_name, new_quantity, currency)` for user adjustments
    - Support INR (default) and USD toggle with exchange rate conversion
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8_

  - [x] 10.3 Create cost estimation router
    - Create `app/routers/cost.py` with endpoints:
      - `GET /api/v1/cost/estimate/{design_id}` - get cost estimate
      - `PUT /api/v1/cost/adjust` - adjust quantity and recalculate
      - `GET /api/v1/cost/currency/{currency}` - toggle currency
    - _Requirements: 5.1, 5.2, 5.7, 5.8_

  - [ ]* 10.4 Write property tests for cost estimation
    - **Property 11: Cost calculation is the sum of available resource subtotals**
    - **Property 12: Spot price fallback preserves staleness indicator**
    - **Property 13: Currency conversion round-trip preserves value**
    - **Validates: Requirements 5.1, 5.2, 5.4, 5.5, 5.8**

- [x] 11. Implement virtual try-on service
  - [x] 11.1 Implement Gemini client wrapper
    - Create `app/services/gemini_client.py` with `GeminiImageClient` class
    - Implement `generate_tryon(jewelry_image, user_photo, instruction)` method
    - Construct Gemini 2.0 Flash request with multimodal input (text + images)
    - Set `responseModalities: ["TEXT", "IMAGE"]`
    - Handle 20s timeout with retry suggestion
    - Parse response to extract composite image
    - _Requirements: 6.1_

  - [x] 11.2 Implement virtual try-on service
    - Create `app/services/virtual_tryon.py` with `VirtualTryOnService` class
    - Implement `generate_tryon(jewelry_image_id, user_photo, reuse_photo)` method
    - Validate user photo (single person, supported format, ≥500×500)
    - If `reuse_photo=True`: retrieve previously uploaded photo from session
    - Construct Gemini prompt for jewelry placement (type-based positioning)
    - Upload composite to S3, save to session
    - Return composite URL + original photo URL for side-by-side comparison
    - Handle errors: multiple people (400), body part not detected (400), low resolution (400)
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.10_

  - [x] 11.3 Create virtual try-on router
    - Create `app/routers/tryon.py` with `POST /api/v1/tryon/generate` endpoint
    - Accept multipart form with optional photo upload
    - Support `reuse_photo` flag
    - _Requirements: 6.1, 6.7, 6.9_

  - [ ]* 11.4 Write property test for virtual try-on
    - **Property 14: Virtual try-on photo reuse across designs**
    - **Validates: Requirements 6.9**

- [x] 12. Checkpoint - Backend services verification
  - Ensure all tests pass, ask the user if questions arise.

- [x] 13. Implement frontend authentication
  - [x] 13.1 Implement auth provider and login form
    - Create `frontend/src/components/auth/AuthProvider.tsx` with Cognito auth context
    - Create `frontend/src/components/auth/LoginForm.tsx` with username/password form
    - Create `frontend/src/hooks/useAuth.ts` hook for auth state management
    - Store JWT tokens in memory, attach to API requests via Axios interceptor
    - Handle login errors with generic message (no credential-specific info)
    - Handle Cognito unavailability with service unavailable message
    - Implement logout with token invalidation
    - _Requirements: 8.1, 8.2, 8.4, 8.5, 8.6_

- [x] 14. Implement frontend design generation UI
  - [x] 14.1 Implement design input and gallery components
    - Create `frontend/src/components/design/DesignInput.tsx` with image upload + text input
    - Implement client-side validation: text 10–1000 chars, image JPEG/PNG/WebP ≤ 10MB
    - Create `frontend/src/components/design/DesignGallery.tsx` with 4-image grid display
    - Create `frontend/src/components/design/DesignSelector.tsx` for selecting/approving designs
    - Show loading state during generation (up to 30s)
    - Display error messages with suggestions on failure
    - _Requirements: 1.1, 1.2, 1.3, 1.5, 1.6, 1.7, 1.8_

- [x] 15. Implement frontend material customization UI
  - [x] 15.1 Implement material picker and preview components
    - Create `frontend/src/components/material/MaterialPicker.tsx` with 5 material options
    - Create `frontend/src/components/material/MaterialPreview.tsx` with before/after comparison
    - Display version history with ability to revert to any prior version
    - Show alternative materials on failure
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

- [x] 16. Implement frontend accessory matching UI
  - [x] 16.1 Implement accessory matching components
    - Create `frontend/src/components/accessory/AccessoryTypeSelector.tsx` with 7 accessory types
    - Create `frontend/src/components/accessory/SampleGallery.tsx` for pre-loaded samples
    - Create `frontend/src/components/accessory/AccessoryResults.tsx` for matched results display
    - Support 3 source modes: upload image, select system-generated design, select sample
    - Show retry prompts on style identification failure (up to 3 retries)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.6_

- [x] 17. Implement frontend resource identification and cost estimation UI
  - [x] 17.1 Implement resource breakdown and cost components
    - Create `frontend/src/components/resource/ResourceBreakdown.tsx` showing materials with confidence
    - Create `frontend/src/components/resource/ManualResourceInput.tsx` for unidentified materials
    - Create `frontend/src/components/cost/CostEstimate.tsx` with price display per resource
    - Create `frontend/src/components/cost/CostAdjuster.tsx` with weight/carat sliders
    - Create `frontend/src/components/cost/CurrencyToggle.tsx` for INR/USD switch
    - Show staleness warnings when prices are not current
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8_

- [x] 18. Implement frontend virtual try-on UI
  - [x] 18.1 Implement virtual try-on components
    - Create `frontend/src/components/tryon/PhotoUpload.tsx` with photo upload and validation
    - Create `frontend/src/components/tryon/TryOnResult.tsx` for composite display
    - Create `frontend/src/components/tryon/SideBySide.tsx` for comparison view
    - Support photo reuse across different jewelry designs
    - Display specific error messages for multi-person, body part, and resolution issues
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.6, 6.7, 6.8, 6.9, 6.10_

- [x] 19. Implement frontend session management UI
  - [x] 19.1 Implement session history and branching components
    - Create `frontend/src/components/session/SessionHistory.tsx` with item timeline
    - Create `frontend/src/components/session/BranchExplorer.tsx` for branch navigation
    - Create `frontend/src/hooks/useDesignSession.ts` for session state management
    - Display session expiry warning
    - Show branch limit feedback
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_

- [x] 20. Checkpoint - Frontend verification
  - Ensure all tests pass, ask the user if questions arise.

- [x] 21. Integration wiring and end-to-end flow
  - [x] 21.1 Wire all backend routers and middleware together
    - Update `app/main.py` to include all routers (auth, designs, materials, accessories, resources, cost, tryon, session)
    - Add auth middleware to all protected routes
    - Configure CORS for frontend origin
    - Add global error handler for consistent error response format
    - _Requirements: 8.1, 8.3_

  - [x] 21.2 Wire frontend routing and page layout
    - Create `frontend/src/App.tsx` with protected route layout
    - Implement main workflow page with tab/step navigation across features
    - Connect all components to API service layer
    - Handle auth redirect for unauthenticated users
    - _Requirements: 8.6_

  - [ ]* 21.3 Write integration tests for end-to-end workflows
    - Test full design workflow: login → generate → select material → match accessories → identify resources → estimate cost → try on
    - Test session expiry and new session creation
    - Test photo reuse across multiple try-on requests
    - Use mocked Bedrock, Gemini, and DynamoDB (moto)
    - _Requirements: 1.1, 2.1, 3.1, 4.1, 5.1, 6.1, 7.1, 8.1_

- [x] 22. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document (19 properties total)
- Unit tests validate specific examples and edge cases
- Backend uses Python (FastAPI + Pydantic), frontend uses TypeScript (React + Vite)
- External services (Bedrock, Gemini, DynamoDB, Cognito) should be mocked in tests using `moto` and custom fixtures
- The Hypothesis library is used for property-based testing with `@settings(max_examples=200, deadline=None)` for AI-related tests

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.3"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["2.1", "3.1", "4.1"] },
    { "id": 3, "tasks": ["2.2", "2.3", "3.2", "3.3"] },
    { "id": 4, "tasks": ["6.1", "6.3", "6.4"] },
    { "id": 5, "tasks": ["6.2", "6.5", "8.2"] },
    { "id": 6, "tasks": ["6.6", "6.7", "7.1", "8.1"] },
    { "id": 7, "tasks": ["7.2", "7.3", "8.3", "8.4", "9.1"] },
    { "id": 8, "tasks": ["9.2", "9.3", "10.1"] },
    { "id": 9, "tasks": ["10.2", "10.3", "10.4", "11.1"] },
    { "id": 10, "tasks": ["11.2", "11.3", "11.4"] },
    { "id": 11, "tasks": ["13.1"] },
    { "id": 12, "tasks": ["14.1", "15.1"] },
    { "id": 13, "tasks": ["16.1", "17.1"] },
    { "id": 14, "tasks": ["18.1", "19.1"] },
    { "id": 15, "tasks": ["21.1", "21.2"] },
    { "id": 16, "tasks": ["21.3"] }
  ]
}
```
