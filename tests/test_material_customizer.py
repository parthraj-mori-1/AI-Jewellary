"""Unit tests for the MaterialCustomizerService."""

import base64
import uuid
from datetime import datetime, timezone
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from app.config.settings import Settings
from app.models.enums import MaterialType
from app.models.material import MaterialChangeResponse
from app.models.session import SessionItem
from app.services.bedrock_client import (
    BedrockContentFilterError,
    BedrockServiceError,
    BedrockTimeoutError,
)
from app.services.material_customizer import (
    MATERIAL_DISPLAY_NAMES,
    MaterialCustomizationError,
    MaterialCustomizerService,
)


@pytest.fixture
def settings():
    """Create test settings."""
    return Settings(
        aws_region="us-east-1",
        aws_access_key_id="test-key",
        aws_secret_access_key="test-secret",
        s3_bucket_name="test-bucket",
        s3_presigned_url_expiry=3600,
        dynamodb_sessions_table="test-sessions",
    )


@pytest.fixture
def sample_image_bytes():
    """Generate a small PNG image as bytes."""
    img = Image.new("RGB", (512, 512), color=(255, 215, 0))
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def sample_image_base64(sample_image_bytes):
    """Generate base64-encoded image."""
    return base64.b64encode(sample_image_bytes).decode("utf-8")


@pytest.fixture
def mock_storage_service():
    """Create a mock S3StorageService."""
    service = MagicMock()
    service._bucket_name = "test-bucket"
    service._s3_client = MagicMock()
    service.upload_image = AsyncMock(return_value="users/user-1/materials/new-image.png")
    service.get_presigned_url = AsyncMock(
        return_value="https://test-bucket.s3.amazonaws.com/users/user-1/materials/new-image.png"
    )
    return service


@pytest.fixture
def mock_session_manager():
    """Create a mock SessionManager."""
    manager = MagicMock()
    manager.get_session = AsyncMock()
    manager.add_item = AsyncMock()
    return manager


@pytest.fixture
def mock_bedrock_client(sample_image_base64):
    """Create a mock BedrockImageClient that returns a valid image."""
    client = MagicMock()
    client.invoke_titan_image = MagicMock(return_value=[sample_image_base64])
    return client


@pytest.fixture
def source_session_item():
    """A sample session item representing a source design."""
    return SessionItem(
        item_id="design-001",
        item_type="design",
        image_url="users/user-1/designs/original.png",
        metadata={"prompt": "golden necklace"},
        created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
        is_selected=False,
        parent_id=None,
    )


@pytest.fixture
def service(mock_storage_service, mock_session_manager, mock_bedrock_client, settings):
    """Create a MaterialCustomizerService with all mocked dependencies."""
    return MaterialCustomizerService(
        storage_service=mock_storage_service,
        session_manager=mock_session_manager,
        bedrock_client=mock_bedrock_client,
        settings=settings,
    )


class TestBuildMaterialPrompt:
    """Tests for prompt construction."""

    def test_prompt_contains_material_name(self, service):
        """Prompt includes the target material display name."""
        prompt = service._build_material_prompt(MaterialType.YELLOW_GOLD)
        assert "yellow gold" in prompt

    def test_prompt_preserves_design_shape(self, service):
        """Prompt instructs to keep design shape, proportions, and structural details."""
        prompt = service._build_material_prompt(MaterialType.PLATINUM)
        assert "exact same design shape" in prompt
        assert "proportions" in prompt
        assert "structural details" in prompt

    def test_prompt_specifies_surface_only(self, service):
        """Prompt specifies only surface appearance should change."""
        prompt = service._build_material_prompt(MaterialType.ROSE_GOLD)
        assert "surface appearance" in prompt
        assert "color, reflectivity, texture" in prompt

    def test_all_materials_have_display_names(self, service):
        """Every MaterialType has a corresponding display name."""
        for material in MaterialType:
            prompt = service._build_material_prompt(material)
            assert MATERIAL_DISPLAY_NAMES[material] in prompt


class TestGetAlternativeMaterials:
    """Tests for alternative material suggestions."""

    def test_excludes_requested_material(self, service):
        """Alternatives never include the failed material."""
        alternatives = service._get_alternative_materials(MaterialType.SILVER)
        assert MaterialType.SILVER not in alternatives

    def test_returns_at_least_two(self, service):
        """Always returns at least 2 alternatives."""
        for material in MaterialType:
            alternatives = service._get_alternative_materials(material)
            assert len(alternatives) >= 2

    def test_all_alternatives_are_valid_materials(self, service):
        """All alternatives are valid MaterialType values."""
        alternatives = service._get_alternative_materials(MaterialType.PLATINUM)
        for alt in alternatives:
            assert alt in MaterialType


class TestApplyMaterial:
    """Tests for the apply_material method."""

    @pytest.mark.asyncio
    async def test_successful_material_change(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, source_session_item, sample_image_bytes
    ):
        """Successful material change returns correct response."""
        # Setup: session contains the source design
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[source_session_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )

        # Mock S3 get_object to return image bytes
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }

        result = await service.apply_material(
            design_image_id="design-001",
            target_material=MaterialType.ROSE_GOLD,
            user_id="user-1",
            session_id="session-001",
        )

        assert isinstance(result, MaterialChangeResponse)
        assert result.original_image_id == "design-001"
        assert result.material_applied == MaterialType.ROSE_GOLD
        assert result.new_image_url is not None
        assert result.new_image_id is not None

    @pytest.mark.asyncio
    async def test_invokes_bedrock_with_image_variation(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, source_session_item, sample_image_bytes
    ):
        """Material change uses IMAGE_VARIATION task type."""
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[source_session_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }

        await service.apply_material(
            design_image_id="design-001",
            target_material=MaterialType.WHITE_GOLD,
            user_id="user-1",
            session_id="session-001",
        )

        mock_bedrock_client.invoke_titan_image.assert_called_once()
        call_args = mock_bedrock_client.invoke_titan_image.call_args
        assert call_args[1]["task_type"] == "IMAGE_VARIATION"
        assert "white gold" in call_args[1]["params"]["text"]
        assert call_args[1]["config"]["numberOfImages"] == 1

    @pytest.mark.asyncio
    async def test_uploads_result_to_materials_category(
        self, service, mock_session_manager, mock_storage_service,
        source_session_item, sample_image_bytes
    ):
        """Result is uploaded to the 'materials' S3 category."""
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[source_session_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }

        await service.apply_material(
            design_image_id="design-001",
            target_material=MaterialType.SILVER,
            user_id="user-1",
            session_id="session-001",
        )

        mock_storage_service.upload_image.assert_called_once()
        call_kwargs = mock_storage_service.upload_image.call_args[1]
        assert call_kwargs["user_id"] == "user-1"
        assert call_kwargs["category"] == "materials"
        assert call_kwargs["content_type"] == "image/png"

    @pytest.mark.asyncio
    async def test_saves_to_session_with_parent_id(
        self, service, mock_session_manager, mock_storage_service,
        source_session_item, sample_image_bytes
    ):
        """New item is saved to session with parent_id pointing to source."""
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[source_session_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }

        await service.apply_material(
            design_image_id="design-001",
            target_material=MaterialType.PLATINUM,
            user_id="user-1",
            session_id="session-001",
        )

        mock_session_manager.add_item.assert_called_once()
        # add_item is called with positional args: (user_id, session_id, item)
        added_item = mock_session_manager.add_item.call_args[0][2]
        assert added_item.parent_id == "design-001"
        assert added_item.item_type == "material_change"
        assert added_item.metadata["material_applied"] == "platinum"
        assert added_item.metadata["source_design_id"] == "design-001"

    @pytest.mark.asyncio
    async def test_design_not_found_raises_value_error(
        self, service, mock_session_manager
    ):
        """Raises ValueError when design_image_id is not in session."""
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )

        with pytest.raises(ValueError, match="not found in session"):
            await service.apply_material(
                design_image_id="nonexistent",
                target_material=MaterialType.YELLOW_GOLD,
                user_id="user-1",
                session_id="session-001",
            )

    @pytest.mark.asyncio
    async def test_bedrock_timeout_raises_with_alternatives(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, source_session_item, sample_image_bytes
    ):
        """BedrockTimeoutError raises MaterialCustomizationError with alternatives."""
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[source_session_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }
        mock_bedrock_client.invoke_titan_image.side_effect = BedrockTimeoutError(
            "Request timed out"
        )

        with pytest.raises(MaterialCustomizationError) as exc_info:
            await service.apply_material(
                design_image_id="design-001",
                target_material=MaterialType.YELLOW_GOLD,
                user_id="user-1",
                session_id="session-001",
            )

        assert len(exc_info.value.alternatives) >= 2
        assert MaterialType.YELLOW_GOLD not in exc_info.value.alternatives

    @pytest.mark.asyncio
    async def test_bedrock_content_filter_raises_with_alternatives(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, source_session_item, sample_image_bytes
    ):
        """BedrockContentFilterError raises MaterialCustomizationError with alternatives."""
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[source_session_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }
        mock_bedrock_client.invoke_titan_image.side_effect = BedrockContentFilterError(
            "Content filtered"
        )

        with pytest.raises(MaterialCustomizationError) as exc_info:
            await service.apply_material(
                design_image_id="design-001",
                target_material=MaterialType.SILVER,
                user_id="user-1",
                session_id="session-001",
            )

        assert len(exc_info.value.alternatives) >= 2
        assert MaterialType.SILVER not in exc_info.value.alternatives

    @pytest.mark.asyncio
    async def test_bedrock_service_error_raises_with_alternatives(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, source_session_item, sample_image_bytes
    ):
        """BedrockServiceError raises MaterialCustomizationError with alternatives."""
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[source_session_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }
        mock_bedrock_client.invoke_titan_image.side_effect = BedrockServiceError(
            "Service unavailable"
        )

        with pytest.raises(MaterialCustomizationError) as exc_info:
            await service.apply_material(
                design_image_id="design-001",
                target_material=MaterialType.ROSE_GOLD,
                user_id="user-1",
                session_id="session-001",
            )

        assert len(exc_info.value.alternatives) >= 2

    @pytest.mark.asyncio
    async def test_empty_images_response_raises_with_alternatives(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, source_session_item, sample_image_bytes
    ):
        """Empty Bedrock response raises MaterialCustomizationError with alternatives."""
        from app.models.session import Session

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[source_session_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }
        mock_bedrock_client.invoke_titan_image.return_value = []

        with pytest.raises(MaterialCustomizationError) as exc_info:
            await service.apply_material(
                design_image_id="design-001",
                target_material=MaterialType.WHITE_GOLD,
                user_id="user-1",
                session_id="session-001",
            )

        assert len(exc_info.value.alternatives) >= 2


class TestVersionHistory:
    """Tests for version history tracking."""

    @pytest.mark.asyncio
    async def test_version_history_includes_original_and_new(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, sample_image_bytes
    ):
        """Version history contains original + new material change."""
        from app.models.session import Session

        original_item = SessionItem(
            item_id="design-001",
            item_type="design",
            image_url="users/user-1/designs/original.png",
            metadata={"prompt": "golden necklace"},
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            is_selected=False,
            parent_id=None,
        )

        # First call: returns session with just the original
        # Second call: returns session with original + new material change
        call_count = [0]
        
        async def dynamic_get_session(user_id, session_id):
            call_count[0] += 1
            if call_count[0] == 1:
                return Session(
                    user_id="user-1",
                    items=[original_item],
                    created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
                    ttl=1704153600,
                    branches={},
                )
            else:
                # After add_item, the session now includes the new item
                # add_item called with positional args: (user_id, session_id, item)
                new_item_id = mock_session_manager.add_item.call_args[0][2].item_id
                new_item = SessionItem(
                    item_id=new_item_id,
                    item_type="material_change",
                    image_url="users/user-1/materials/new-image.png",
                    metadata={"material_applied": "rose_gold"},
                    created_at=datetime(2024, 1, 1, 12, 1, 0, tzinfo=timezone.utc),
                    is_selected=False,
                    parent_id="design-001",
                )
                return Session(
                    user_id="user-1",
                    items=[original_item, new_item],
                    created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
                    ttl=1704153600,
                    branches={"design-001": [new_item_id]},
                )

        mock_session_manager.get_session.side_effect = dynamic_get_session
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }

        result = await service.apply_material(
            design_image_id="design-001",
            target_material=MaterialType.ROSE_GOLD,
            user_id="user-1",
            session_id="session-001",
        )

        # History should contain original + new
        assert len(result.version_history) == 2
        assert result.version_history[0] == "design-001"
        assert result.version_history[1] == result.new_image_id

    @pytest.mark.asyncio
    async def test_version_history_chain_with_multiple_changes(self, service):
        """Version history correctly chains multiple material changes."""
        from app.models.session import Session

        # Simulate: design-001 -> mat-002 -> mat-003
        items = [
            SessionItem(
                item_id="design-001",
                item_type="design",
                image_url="users/user-1/designs/original.png",
                metadata={},
                created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
                parent_id=None,
            ),
            SessionItem(
                item_id="mat-002",
                item_type="material_change",
                image_url="users/user-1/materials/gold.png",
                metadata={"material_applied": "yellow_gold"},
                created_at=datetime(2024, 1, 1, 12, 1, 0, tzinfo=timezone.utc),
                parent_id="design-001",
            ),
            SessionItem(
                item_id="mat-003",
                item_type="material_change",
                image_url="users/user-1/materials/silver.png",
                metadata={"material_applied": "silver"},
                created_at=datetime(2024, 1, 1, 12, 2, 0, tzinfo=timezone.utc),
                parent_id="mat-002",
            ),
        ]

        session = Session(
            user_id="user-1",
            items=items,
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={"design-001": ["mat-002"], "mat-002": ["mat-003"]},
        )

        service._session_manager.get_session.return_value = session

        history = await service._get_version_history("user-1", "session-001", "mat-003")

        assert history == ["design-001", "mat-002", "mat-003"]


class TestApplyMaterialToVariousSources:
    """Tests that material change works on any generated design source."""

    @pytest.mark.asyncio
    async def test_apply_to_accessory_matcher_output(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, sample_image_bytes
    ):
        """Material change applies to Accessory_Matcher output."""
        from app.models.session import Session

        accessory_item = SessionItem(
            item_id="acc-001",
            item_type="accessory_match",
            image_url="users/user-1/accessories/ring.png",
            metadata={"accessory_type": "ring"},
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            parent_id=None,
        )

        mock_session_manager.get_session.return_value = Session(
            user_id="user-1",
            items=[accessory_item],
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            ttl=1704153600,
            branches={},
        )
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }

        result = await service.apply_material(
            design_image_id="acc-001",
            target_material=MaterialType.PLATINUM,
            user_id="user-1",
            session_id="session-001",
        )

        assert result.original_image_id == "acc-001"
        assert result.material_applied == MaterialType.PLATINUM

    @pytest.mark.asyncio
    async def test_apply_to_previously_material_customized(
        self, service, mock_session_manager, mock_storage_service,
        mock_bedrock_client, sample_image_bytes
    ):
        """Material change applies to a previously material-customized design."""
        from app.models.session import Session

        original = SessionItem(
            item_id="design-001",
            item_type="design",
            image_url="users/user-1/designs/original.png",
            metadata={},
            created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            parent_id=None,
        )
        material_item = SessionItem(
            item_id="mat-001",
            item_type="material_change",
            image_url="users/user-1/materials/gold.png",
            metadata={"material_applied": "yellow_gold"},
            created_at=datetime(2024, 1, 1, 12, 1, 0, tzinfo=timezone.utc),
            parent_id="design-001",
        )

        call_count = [0]

        async def dynamic_get_session(user_id, session_id):
            call_count[0] += 1
            if call_count[0] == 1:
                return Session(
                    user_id="user-1",
                    items=[original, material_item],
                    created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
                    ttl=1704153600,
                    branches={"design-001": ["mat-001"]},
                )
            else:
                # add_item called with positional args: (user_id, session_id, item)
                new_item_id = mock_session_manager.add_item.call_args[0][2].item_id
                new_mat = SessionItem(
                    item_id=new_item_id,
                    item_type="material_change",
                    image_url="users/user-1/materials/new.png",
                    metadata={"material_applied": "silver"},
                    created_at=datetime(2024, 1, 1, 12, 2, 0, tzinfo=timezone.utc),
                    parent_id="mat-001",
                )
                return Session(
                    user_id="user-1",
                    items=[original, material_item, new_mat],
                    created_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
                    ttl=1704153600,
                    branches={"design-001": ["mat-001"], "mat-001": [new_item_id]},
                )

        mock_session_manager.get_session.side_effect = dynamic_get_session
        mock_storage_service._s3_client.get_object.return_value = {
            "Body": MagicMock(read=MagicMock(return_value=sample_image_bytes))
        }

        result = await service.apply_material(
            design_image_id="mat-001",
            target_material=MaterialType.SILVER,
            user_id="user-1",
            session_id="session-001",
        )

        assert result.original_image_id == "mat-001"
        assert result.material_applied == MaterialType.SILVER
        # Chain: design-001 -> mat-001 -> new
        assert len(result.version_history) == 3
        assert result.version_history[0] == "design-001"
        assert result.version_history[1] == "mat-001"
