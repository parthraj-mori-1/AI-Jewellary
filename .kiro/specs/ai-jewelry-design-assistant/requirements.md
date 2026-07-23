# Requirements Document

## Introduction

The AI Jewelry Design Assistant is a demo-ready tool for the jewelry industry that enables users to generate jewelry design concepts from sketches, images, or text descriptions. It provides material customization, accessory matching, resource identification with live cost estimation, and virtual try-on capabilities. The system leverages AI image generation (AWS Bedrock) and vision models (Gemini 3.1 Flash Lite) with a FastAPI backend to deliver an end-to-end jewelry design exploration experience.

**Demo Assumptions:** This system is designed as a demonstration application. No rate limiting is required. Deployment is single-region. Low traffic volume is assumed throughout.

## Glossary

- **Design_Generator**: The AI subsystem responsible for generating jewelry design images from user inputs (sketches, images, text prompts) using AWS Bedrock models
- **Material_Customizer**: The subsystem that applies material changes (gold, silver, platinum, rose gold, etc.) to any generated or accessory-matched jewelry designs
- **Accessory_Matcher**: The AI subsystem that generates matching accessory designs (rings, nose rings, ear balis, bangles, necklaces) based on an existing jewelry piece (uploaded image, system-generated design, or pre-loaded sample)
- **Resource_Identifier**: The vision model subsystem that analyzes approved jewelry designs to identify materials, gems, and metals used
- **Cost_Estimator**: The subsystem that calculates estimated costs using identified resources, live spot prices, and user-adjustable carat/volume parameters
- **Virtual_TryOn**: The subsystem using Gemini 3.1 Flash Lite Image model to composite selected jewelry onto user-provided single-person photos
- **Spot_Price_API**: External live pricing API providing current market rates for metals and gems
- **Design_Session**: A user interaction session containing input, generated designs, customizations, and selections, stored server-side in DynamoDB
- **User**: A jewelry industry professional (designer, retailer, or customer) interacting with the system
- **Auth_System**: The authentication subsystem using AWS Cognito to manage user identity and access
- **Sample_Gallery**: A collection of pre-loaded sample jewelry images available for users to explore system capabilities without uploading their own images

## Requirements

### Requirement 1: Design Generation from User Input

**User Story:** As a User, I want to generate jewelry design images from my rough sketches, reference photos, or text descriptions, so that I can quickly visualize design concepts before committing to production.

#### Acceptance Criteria

1. WHEN a User submits a rough sketch image (JPEG, PNG, or WebP format, maximum 10 MB) with accompanying text description (between 10 and 1000 characters), THE Design_Generator SHALL produce exactly 4 sample jewelry design images based on the combined input within 30 seconds
2. WHEN a User submits a reference jewelry image (JPEG, PNG, or WebP format, maximum 10 MB) with accompanying text description (between 10 and 1000 characters), THE Design_Generator SHALL produce exactly 4 sample jewelry design images that visibly reflect the jewelry type, material, and structural style described in the text and depicted in the reference image, within 30 seconds
3. WHEN a User submits only a text description (between 10 and 1000 characters), THE Design_Generator SHALL produce exactly 4 sample jewelry design images that visibly reflect the jewelry type, material, and style attributes specified in the text, within 30 seconds
4. WHEN a User submits both an image and a text description that conflict in style or attributes, THE Design_Generator SHALL treat the text description as the primary intent modifier and the image as a style and structure reference, giving priority to the text description
5. WHEN the Design_Generator produces sample designs, THE Design_Generator SHALL display all 4 generated images at a minimum resolution of 512x512 pixels in a gallery view that shows all generated images simultaneously with the ability to select individual images
6. IF the Design_Generator fails to produce images from the provided input, THEN THE Design_Generator SHALL display an error message indicating the reason for failure and suggest at least one specific input improvement
7. IF a User submits an image in an unsupported format or exceeding 10 MB, THEN THE Design_Generator SHALL reject the submission and display an error message indicating the accepted formats (JPEG, PNG, WebP) and the maximum file size
8. IF a User submits a text description shorter than 10 characters or longer than 1000 characters, THEN THE Design_Generator SHALL reject the submission and display an error message indicating the acceptable description length range

### Requirement 2: Material Customization

**User Story:** As a User, I want to change the material of any generated jewelry design (gold, silver, platinum, rose gold), so that I can explore how the same design looks in different materials.

#### Acceptance Criteria

1. WHEN a User selects any generated design (including designs from Design_Generator, Accessory_Matcher, or any system-generated output) and chooses a different material from the supported materials list, THE Material_Customizer SHALL produce a new image showing the design rendered in the selected material within 15 seconds
2. THE Material_Customizer SHALL support at minimum the following materials: yellow gold, white gold, rose gold, silver, and platinum
3. WHEN the Material_Customizer applies a material change, THE Material_Customizer SHALL preserve the original design's geometric shape, proportions, and structural details such that only surface appearance (color, reflectivity, texture) differs between the original and the material-changed version
4. IF the Material_Customizer cannot apply the requested material to the design, THEN THE Material_Customizer SHALL inform the User with an error message indicating the reason for the failure and display at least 2 alternative materials from the supported materials list that are compatible with the design
5. WHEN a material change is applied, THE Material_Customizer SHALL retain the previously generated material version so the User can revert to any prior material selection without re-generation
6. THE Material_Customizer SHALL accept designs from any source within the system including Design_Generator output, Accessory_Matcher output, and previously material-customized designs

### Requirement 3: Accessory Matching

**User Story:** As a User, I want to generate matching accessory designs based on my existing jewelry piece, uploaded image, or system-generated design, so that I can create a coordinated jewelry set.

#### Acceptance Criteria

1. WHEN a User uploads an image of existing jewelry (JPEG, PNG, or WEBP format, maximum 10 MB) and selects one or more accessory types to match, THE Accessory_Matcher SHALL generate at least 2 design images per selected accessory type that maintain visual coherence with the original piece in terms of design motifs, metal type, and gem style, within 30 seconds per accessory type
2. WHEN a User selects a system-generated design (from Design_Generator or Material_Customizer) and selects one or more accessory types to match, THE Accessory_Matcher SHALL generate at least 2 design images per selected accessory type that maintain visual coherence with the selected design, within 30 seconds per accessory type
3. THE Accessory_Matcher SHALL provide a Sample_Gallery of pre-loaded sample jewelry images that Users can select as a base for accessory matching without uploading their own images
4. THE Accessory_Matcher SHALL support matching for the following accessory types: rings, nose rings, ear balis, bangles, necklaces, pendants, and earrings
5. THE Accessory_Matcher SHALL produce each generated design as an image with a minimum resolution of 512×512 pixels in PNG or JPEG format
6. IF the Accessory_Matcher cannot identify the style of the uploaded jewelry after analyzing the image, THEN THE Accessory_Matcher SHALL display a message indicating the style could not be determined and prompt the User to provide an additional text description of the piece or upload a clearer image, allowing up to 3 re-attempts before displaying a message indicating the request cannot be processed
7. IF the uploaded image exceeds 10 MB or is not in JPEG, PNG, or WEBP format, THEN THE Accessory_Matcher SHALL reject the upload and display a message indicating the accepted formats and maximum file size

### Requirement 4: Resource Identification

**User Story:** As a User, I want the system to automatically identify materials, gems, and metals used in my selected jewelry designs, so that I can understand what resources are needed for production.

#### Acceptance Criteria

1. WHEN a User approves one or more jewelry designs, THE Resource_Identifier SHALL analyze each design image and produce a list of identified resources including metals, gems, and diamonds within 20 seconds per design
2. THE Resource_Identifier SHALL categorize each identified resource by type (metal, gemstone, diamond) and provide an estimated weight range in grams for metals and an estimated carat range for gemstones and diamonds
3. WHEN the Resource_Identifier completes analysis, THE Resource_Identifier SHALL display the resource breakdown alongside the corresponding design image
4. IF the Resource_Identifier cannot identify a material with at least 70% confidence, THEN THE Resource_Identifier SHALL flag the material as unidentified, display its confidence score, and allow the User to manually specify the resource type from a predefined list of supported materials
5. IF the Resource_Identifier fails to complete analysis within 20 seconds, THEN THE Resource_Identifier SHALL display a timeout error and offer the User the option to retry or manually specify resources

### Requirement 5: Cost Estimation with Live Pricing

**User Story:** As a User, I want to estimate the material cost of my selected jewelry designs using live market prices, so that I can make informed decisions about production feasibility.

#### Acceptance Criteria

1. WHEN the Resource_Identifier completes resource identification for a design, THE Cost_Estimator SHALL fetch current spot prices from the Spot_Price_API and calculate an estimated material cost within 10 seconds
2. WHEN the User adjusts the carat value or volume for any identified material, THE Cost_Estimator SHALL recalculate and display the updated total estimated cost within 2 seconds
3. WHEN the Spot_Price_API returns current prices, THE Cost_Estimator SHALL display the price per weight unit used for that material alongside the total estimated cost for each resource
4. IF the Spot_Price_API is unavailable, THEN THE Cost_Estimator SHALL display the last known prices with a timestamp indicating when prices were last updated and a warning that prices may not be current
5. IF the Spot_Price_API does not return a price for a specific material, THEN THE Cost_Estimator SHALL indicate that the price is unavailable for that material and exclude it from the total estimated cost
6. THE Cost_Estimator SHALL display all cost estimates in INR (Indian Rupees) by default
7. THE Cost_Estimator SHALL support only two currencies: INR (Indian Rupees) and USD (US Dollars), and SHALL allow the User to toggle between these two currencies
8. WHEN the User toggles the currency, THE Cost_Estimator SHALL recalculate and display all cost values in the selected currency within 2 seconds

### Requirement 6: Virtual Try-On

**User Story:** As a User, I want to try on selected jewelry designs on my own photo, so that I can visualize how the jewelry looks on me before making a decision.

#### Acceptance Criteria

1. WHEN a User uploads a personal photo containing exactly one person and selects a jewelry design, THE Virtual_TryOn SHALL generate a composite image showing the jewelry placed on the User in the photo within 20 seconds
2. THE Virtual_TryOn SHALL support only single-person photos for virtual try-on processing
3. IF the Virtual_TryOn detects multiple people in the uploaded photo, THEN THE Virtual_TryOn SHALL display a message asking the User to crop the photo to contain only a single person and re-upload
4. THE Virtual_TryOn SHALL position the jewelry centered on the detected body part based on the jewelry type (necklace on neck, ring on finger, earring on ear, bangle on wrist) and scale the jewelry to match the detected body part dimensions
5. WHEN generating the composite image, THE Virtual_TryOn SHALL scale the jewelry proportionally to the detected body part dimensions and match the color temperature of the jewelry rendering to the dominant color temperature of the User photo
6. IF the Virtual_TryOn cannot detect the appropriate body part for jewelry placement in the User photo, THEN THE Virtual_TryOn SHALL display an error message indicating which body part could not be detected and request a photo where the relevant body area is unobstructed and fully visible
7. WHEN the virtual try-on is complete, THE Virtual_TryOn SHALL allow the User to compare the try-on result side-by-side with the original photo
8. IF the uploaded photo is not in a supported image format (JPEG, PNG, or WebP) or exceeds 10 MB in file size, THEN THE Virtual_TryOn SHALL reject the upload and display an error message indicating the accepted formats and maximum file size
9. WHEN a composite image has been generated and the User selects a different jewelry design, THE Virtual_TryOn SHALL generate a new composite image using the same uploaded photo without requiring the User to re-upload
10. IF the uploaded photo has a resolution below 500×500 pixels, THEN THE Virtual_TryOn SHALL reject the photo and inform the User of the minimum resolution requirement

### Requirement 7: Design Session Management

**User Story:** As a User, I want my design explorations, customizations, and selections preserved within a session, so that I can review and compare my options throughout the design process.

#### Acceptance Criteria

1. THE Design_Session SHALL store session data server-side in DynamoDB using the Cognito user ID as the partition key
2. THE Design_Session SHALL maintain a history of up to 50 items including generated designs, material customizations, and accessory matches created during the session
3. THE Design_Session SHALL retain session data with a 24-hour TTL (time-to-live), after which the session data is automatically expired and removed from DynamoDB
4. WHEN a User selects or approves a design, THE Design_Session SHALL mark the design as selected and make it available for resource identification, cost estimation, and virtual try-on
5. WHEN a User returns to a previous step in the workflow, THE Design_Session SHALL retain all generated designs, material selections, and accessory matches from prior steps and allow the User to create up to 10 independent branches from any earlier design without modifying the original design state
6. IF the Design_Session expires due to TTL or is interrupted, THEN THE Design_Session SHALL allow the User to start a new session upon returning, with a message indicating the previous session has expired

### Requirement 8: User Authentication

**User Story:** As a User, I want to securely log in to the system, so that my design sessions are associated with my identity and my work is preserved.

#### Acceptance Criteria

1. THE Auth_System SHALL use AWS Cognito with a public app client configuration (client_id only, no client secret) for user authentication
2. WHEN a User provides valid credentials, THE Auth_System SHALL authenticate the User and return a valid session token within 5 seconds
3. WHEN a User is authenticated, THE Auth_System SHALL associate the authenticated Cognito user ID with the Design_Session for session data retrieval and storage
4. IF a User provides invalid credentials, THEN THE Auth_System SHALL reject the login attempt and display an error message indicating the credentials are invalid without specifying which credential (username or password) is incorrect
5. IF the Auth_System cannot reach AWS Cognito, THEN THE Auth_System SHALL display an error message indicating the authentication service is temporarily unavailable and prompt the User to retry
6. WHEN a User requests to log out, THE Auth_System SHALL invalidate the current session token and redirect the User to the login screen
