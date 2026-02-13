-- BMP Database Schema
-- 9 tables: organization, user, membership, brand, brand_document,
--           brand_profile, brand_element, content_check, content_recommendation

-- ============================================================
-- ORGANIZATION — workspace for brand management
-- ============================================================
DEFINE TABLE organization SCHEMAFULL
  PERMISSIONS
    FOR select WHERE id IN (SELECT VALUE org FROM membership WHERE user = $auth.id)
    FOR create WHERE $auth.id != NONE
    FOR update WHERE id IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin'])
    FOR delete WHERE id IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role = 'owner');

DEFINE FIELD name ON organization TYPE string;
DEFINE FIELD slug ON organization TYPE string;
DEFINE FIELD created_at ON organization TYPE datetime DEFAULT time::now();
DEFINE FIELD updated_at ON organization TYPE datetime DEFAULT time::now();

DEFINE INDEX org_slug ON organization FIELDS slug UNIQUE;

-- ============================================================
-- USER — auth via DEFINE ACCESS (argon2 hashing)
-- ============================================================
DEFINE TABLE user SCHEMAFULL
  PERMISSIONS
    FOR select WHERE id = $auth.id
    FOR update WHERE id = $auth.id
    FOR delete NONE
    FOR create NONE;

DEFINE FIELD email ON user TYPE string ASSERT string::is::email($value);
DEFINE FIELD password ON user TYPE string;
DEFINE FIELD name ON user TYPE string;
DEFINE FIELD enabled ON user TYPE bool DEFAULT true;
DEFINE FIELD created_at ON user TYPE datetime DEFAULT time::now();

DEFINE INDEX user_email ON user FIELDS email UNIQUE;

DEFINE ACCESS account ON DATABASE TYPE RECORD
  SIGNUP (
    CREATE user CONTENT {
      email: $email,
      password: crypto::argon2::generate($password),
      name: $name
    }
  )
  SIGNIN (
    SELECT * FROM user
    WHERE email = $email
    AND crypto::argon2::compare(password, $password)
  )
  AUTHENTICATE {
    IF !$auth.enabled { THROW 'Account disabled' };
    RETURN $auth;
  }
  DURATION FOR TOKEN 15m, FOR SESSION 12h;

-- ============================================================
-- MEMBERSHIP — user <-> org join table
-- ============================================================
DEFINE TABLE membership SCHEMAFULL
  PERMISSIONS
    FOR select WHERE org IN (SELECT VALUE org FROM membership WHERE user = $auth.id)
    FOR create WHERE org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin'])
    FOR update WHERE org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin'])
    FOR delete WHERE org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role = 'owner');

DEFINE FIELD user ON membership TYPE record<user>;
DEFINE FIELD org ON membership TYPE record<organization>;
DEFINE FIELD role ON membership TYPE string DEFAULT 'member'
  ASSERT $value IN ['owner', 'admin', 'member', 'viewer'];
DEFINE FIELD created_at ON membership TYPE datetime DEFAULT time::now();

DEFINE INDEX membership_unique ON membership FIELDS user, org UNIQUE;

-- ============================================================
-- BRAND — per org, slug, status
-- ============================================================
DEFINE TABLE brand SCHEMAFULL
  PERMISSIONS
    FOR select WHERE org IN (SELECT VALUE org FROM membership WHERE user = $auth.id)
    FOR create WHERE org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR update WHERE org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR delete WHERE org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin']);

DEFINE FIELD name ON brand TYPE string;
DEFINE FIELD slug ON brand TYPE string;
DEFINE FIELD description ON brand TYPE option<string>;
DEFINE FIELD org ON brand TYPE record<organization>;
DEFINE FIELD status ON brand TYPE string DEFAULT 'draft'
  ASSERT $value IN ['draft', 'active', 'archived'];
DEFINE FIELD created_at ON brand TYPE datetime DEFAULT time::now();
DEFINE FIELD updated_at ON brand TYPE datetime DEFAULT time::now();

DEFINE INDEX brand_slug_org ON brand FIELDS slug, org UNIQUE;

-- ============================================================
-- BRAND_DOCUMENT — uploaded files (PDF, images)
-- ============================================================
DEFINE TABLE brand_document SCHEMAFULL
  PERMISSIONS
    FOR select WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id)
    FOR create WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR update WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR delete WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin']);

DEFINE FIELD brand ON brand_document TYPE record<brand>;
DEFINE FIELD filename ON brand_document TYPE string;
DEFINE FIELD original_name ON brand_document TYPE string;
DEFINE FIELD file_path ON brand_document TYPE string;
DEFINE FIELD file_size ON brand_document TYPE int;
DEFINE FIELD mime_type ON brand_document TYPE string;
DEFINE FIELD category ON brand_document TYPE string DEFAULT 'guidelines'
  ASSERT $value IN ['strategy', 'visual', 'tone', 'guidelines', 'example'];
DEFINE FIELD processing_status ON brand_document TYPE string DEFAULT 'pending'
  ASSERT $value IN ['pending', 'processing', 'completed', 'failed'];
DEFINE FIELD extracted_text ON brand_document TYPE option<string>;
DEFINE FIELD created_at ON brand_document TYPE datetime DEFAULT time::now();

-- ============================================================
-- BRAND_PROFILE — AI-generated brand profile (versioned)
-- ============================================================
DEFINE TABLE brand_profile SCHEMAFULL
  PERMISSIONS
    FOR select WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id)
    FOR create WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR update WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR delete WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin']);

DEFINE FIELD brand ON brand_profile TYPE record<brand>;
DEFINE FIELD version ON brand_profile TYPE int DEFAULT 1;
DEFINE FIELD mission ON brand_profile TYPE option<string>;
DEFINE FIELD vision ON brand_profile TYPE option<string>;
DEFINE FIELD values ON brand_profile TYPE option<array>;
DEFINE FIELD personality ON brand_profile TYPE option<string>;
DEFINE FIELD tone_of_voice ON brand_profile TYPE option<string>;
DEFINE FIELD do_list ON brand_profile TYPE option<array>;
DEFINE FIELD dont_list ON brand_profile TYPE option<array>;
DEFINE FIELD target_audience ON brand_profile TYPE option<string>;
DEFINE FIELD key_messages ON brand_profile TYPE option<array>;
DEFINE FIELD status ON brand_profile TYPE string DEFAULT 'pending'
  ASSERT $value IN ['pending', 'processing', 'completed', 'failed'];
DEFINE FIELD created_at ON brand_profile TYPE datetime DEFAULT time::now();

-- ============================================================
-- BRAND_ELEMENT — extracted atoms (colors, fonts, logos, etc.)
-- ============================================================
DEFINE TABLE brand_element SCHEMAFULL
  PERMISSIONS
    FOR select WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id)
    FOR create WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR update WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR delete WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin']);

DEFINE FIELD brand ON brand_element TYPE record<brand>;
DEFINE FIELD element_type ON brand_element TYPE string
  ASSERT $value IN ['color', 'font', 'logo_usage', 'imagery_style', 'spacing', 'icon_style'];
DEFINE FIELD name ON brand_element TYPE string;
DEFINE FIELD value ON brand_element TYPE string;
DEFINE FIELD description ON brand_element TYPE option<string>;
DEFINE FIELD confidence ON brand_element TYPE float DEFAULT 0.8;
DEFINE FIELD source_doc ON brand_element TYPE option<record<brand_document>>;
DEFINE FIELD created_at ON brand_element TYPE datetime DEFAULT time::now();

-- ============================================================
-- CONTENT_CHECK — alignment check results
-- ============================================================
DEFINE TABLE content_check SCHEMAFULL
  PERMISSIONS
    FOR select WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id)
    FOR create WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR update WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR delete WHERE brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin']);

DEFINE FIELD brand ON content_check TYPE record<brand>;
DEFINE FIELD content_type ON content_check TYPE string DEFAULT 'text'
  ASSERT $value IN ['text', 'file'];
DEFINE FIELD content_text ON content_check TYPE option<string>;
DEFINE FIELD content_file ON content_check TYPE option<string>;
DEFINE FIELD original_filename ON content_check TYPE option<string>;
DEFINE FIELD score_overall ON content_check TYPE option<int>;
DEFINE FIELD score_tone ON content_check TYPE option<int>;
DEFINE FIELD score_visual ON content_check TYPE option<int>;
DEFINE FIELD score_message ON content_check TYPE option<int>;
DEFINE FIELD verdict ON content_check TYPE option<string>
  ASSERT $value IN [NONE, 'pass', 'needs_work', 'fail'];
DEFINE FIELD status ON content_check TYPE string DEFAULT 'pending'
  ASSERT $value IN ['pending', 'processing', 'completed', 'failed'];
DEFINE FIELD checked_by ON content_check TYPE option<record<user>>;
DEFINE FIELD created_at ON content_check TYPE datetime DEFAULT time::now();

-- ============================================================
-- CONTENT_RECOMMENDATION — per-check recommendations
-- ============================================================
DEFINE TABLE content_recommendation SCHEMAFULL
  PERMISSIONS
    FOR select WHERE check.brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id)
    FOR create WHERE check.brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin', 'member'])
    FOR update NONE
    FOR delete WHERE check.brand.org IN (SELECT VALUE org FROM membership WHERE user = $auth.id AND role IN ['owner', 'admin']);

DEFINE FIELD check ON content_recommendation TYPE record<content_check>;
DEFINE FIELD category ON content_recommendation TYPE string
  ASSERT $value IN ['tone', 'visual', 'message', 'general'];
DEFINE FIELD severity ON content_recommendation TYPE string
  ASSERT $value IN ['critical', 'suggestion', 'praise'];
DEFINE FIELD title ON content_recommendation TYPE string;
DEFINE FIELD description ON content_recommendation TYPE string;
DEFINE FIELD example ON content_recommendation TYPE option<string>;
DEFINE FIELD created_at ON content_recommendation TYPE datetime DEFAULT time::now();
