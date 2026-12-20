-- Model Manager 1.9.0 additive schema

CREATE TABLE mm_schema_migrations (
	version INTEGER NOT NULL AUTO_INCREMENT, 
	checksum VARCHAR(64) NOT NULL, 
	applied_at INTEGER NOT NULL, 
	PRIMARY KEY (version)
);

CREATE TABLE mm_settings (
	`key` VARCHAR(80) NOT NULL, 
	value TEXT NOT NULL, 
	PRIMARY KEY (`key`)
);

CREATE TABLE mm_users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	username VARCHAR(32) NOT NULL, 
	email VARCHAR(254), 
	display_name VARCHAR(120) NOT NULL, 
	password_hash VARCHAR(300) NOT NULL, 
	`role` VARCHAR(24) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	session_version INTEGER NOT NULL, 
	legacy_id INTEGER, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT mm_user_role CHECK (role IN ('administrator','model','user')), 
	CONSTRAINT mm_user_status CHECK (status IN ('active','suspended','deleted')), 
	UNIQUE (username), 
	UNIQUE (email), 
	UNIQUE (legacy_id)
);

CREATE TABLE mm_rate_limits (
	`key` VARCHAR(64) NOT NULL, 
	attempts INTEGER NOT NULL, 
	window_start INTEGER NOT NULL, 
	PRIMARY KEY (`key`)
);

CREATE TABLE mm_tiktok_accounts (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	open_id VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL, 
	display_name VARCHAR(255), 
	username VARCHAR(80), 
	bio_description TEXT, 
	avatar_url TEXT, 
	profile_deep_link TEXT, 
	is_verified BOOL, 
	follower_count BIGINT, 
	following_count BIGINT, 
	likes_count BIGINT, 
	video_count BIGINT, 
	scopes VARCHAR(160) NOT NULL, 
	has_more BOOL NOT NULL, 
	fetched_ns BIGINT NOT NULL, 
	updated_at BIGINT NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (open_id)
);

CREATE TABLE mm_models (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	owner_id INTEGER NOT NULL, 
	slug VARCHAR(160) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	bio TEXT NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	visibility VARCHAR(16) NOT NULL, 
	tags_json TEXT NOT NULL, 
	categories_json TEXT NOT NULL, 
	links_json MEDIUMTEXT NOT NULL, 
	height_cm FLOAT, 
	weight_kg FLOAT, 
	measurements VARCHAR(120) NOT NULL, 
	appearance TEXT NOT NULL, 
	likes TEXT NOT NULL, 
	dislikes TEXT NOT NULL, 
	avatar_media_id INTEGER, 
	adult_confirmed BOOL NOT NULL, 
	consent_status VARCHAR(24) NOT NULL, 
	consent_note TEXT NOT NULL, 
	biometric_consent BOOL NOT NULL, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT mm_model_status CHECK (status IN ('draft','published','unassigned','archived')), 
	CONSTRAINT mm_model_visibility CHECK (visibility IN ('private','public')), 
	CONSTRAINT mm_model_consent CHECK (consent_status IN ('unconfirmed','granted','revoked')), 
	FOREIGN KEY(owner_id) REFERENCES mm_users (id), 
	UNIQUE (slug)
);

CREATE INDEX ix_mm_models_owner_id ON mm_models (owner_id);

CREATE INDEX ix_mm_models_status ON mm_models (status);

CREATE TABLE mm_reactions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	target_type VARCHAR(20) NOT NULL, 
	target_id INTEGER NOT NULL, 
	vote INTEGER NOT NULL, 
	rating INTEGER, 
	favorite BOOL NOT NULL, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT mm_reaction_unique UNIQUE (user_id, target_type, target_id), 
	CONSTRAINT mm_reaction_vote CHECK (vote IN (-1,0,1)), 
	CONSTRAINT mm_reaction_rating CHECK (rating IS NULL OR (rating >= 1 AND rating <= 5)), 
	FOREIGN KEY(user_id) REFERENCES mm_users (id) ON DELETE CASCADE
);

CREATE INDEX mm_reactions_target ON mm_reactions (target_type, target_id);

CREATE TABLE mm_comments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	target_type VARCHAR(20) NOT NULL, 
	target_id INTEGER NOT NULL, 
	body TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES mm_users (id)
);

CREATE INDEX mm_comments_target ON mm_comments (target_type, target_id, status);

CREATE TABLE mm_reports (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	target_type VARCHAR(20) NOT NULL, 
	target_id INTEGER NOT NULL, 
	reason TEXT NOT NULL, 
	note TEXT NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	reviewer_id INTEGER, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES mm_users (id), 
	FOREIGN KEY(reviewer_id) REFERENCES mm_users (id)
);

CREATE INDEX ix_mm_reports_status ON mm_reports (status);

CREATE TABLE mm_jobs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	owner_id INTEGER NOT NULL, 
	kind VARCHAR(40) NOT NULL, 
	payload TEXT NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	progress INTEGER NOT NULL, 
	result TEXT NOT NULL, 
	error TEXT NOT NULL, 
	attempts INTEGER NOT NULL, 
	lease_token VARCHAR(64), 
	lease_until INTEGER, 
	cancel_requested BOOL NOT NULL, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES mm_users (id)
);

CREATE INDEX ix_mm_jobs_status ON mm_jobs (status);

CREATE INDEX ix_mm_jobs_owner_id ON mm_jobs (owner_id);

CREATE TABLE mm_audit (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	actor_id INTEGER, 
	action VARCHAR(100) NOT NULL, 
	target_type VARCHAR(30) NOT NULL, 
	target_id INTEGER, 
	detail TEXT NOT NULL, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_id) REFERENCES mm_users (id)
);

CREATE INDEX ix_mm_audit_created_at ON mm_audit (created_at);

CREATE TABLE mm_tiktok_videos (
	account_id INTEGER NOT NULL, 
	video_id VARCHAR(64) NOT NULL, 
	title VARCHAR(300), 
	video_description TEXT, 
	share_url TEXT, 
	create_time BIGINT, 
	duration INTEGER, 
	width INTEGER, 
	height INTEGER, 
	like_count BIGINT, 
	comment_count BIGINT, 
	share_count BIGINT, 
	view_count BIGINT, 
	is_aigc BOOL, 
	updated_at BIGINT NOT NULL, 
	PRIMARY KEY (account_id, video_id), 
	FOREIGN KEY(account_id) REFERENCES mm_tiktok_accounts (id) ON DELETE CASCADE
);

CREATE TABLE mm_media (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	owner_id INTEGER NOT NULL, 
	model_id INTEGER, 
	title VARCHAR(300) NOT NULL, 
	description TEXT NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	path TEXT, 
	thumbnail_path TEXT, 
	sha256 VARCHAR(64), 
	dhash VARCHAR(16), 
	mime VARCHAR(80) NOT NULL, 
	size_bytes INTEGER NOT NULL, 
	width INTEGER, 
	height INTEGER, 
	duration FLOAT, 
	source_url TEXT NOT NULL, 
	source_platform VARCHAR(40) NOT NULL, 
	visibility VARCHAR(16) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	tags_json TEXT NOT NULL, 
	category VARCHAR(100) NOT NULL, 
	rights_confirmed BOOL NOT NULL, 
	biometric_consent BOOL NOT NULL, 
	name_hints_json TEXT NOT NULL, 
	review_state VARCHAR(30) NOT NULL, 
	face_score FLOAT, 
	legacy_key VARCHAR(160), 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT mm_media_kind CHECK (kind IN ('image','video','link')), 
	CONSTRAINT mm_media_visibility CHECK (visibility IN ('private','public')), 
	CONSTRAINT mm_media_status CHECK (status IN ('active','deleted')), 
	FOREIGN KEY(owner_id) REFERENCES mm_users (id), 
	FOREIGN KEY(model_id) REFERENCES mm_models (id) ON DELETE SET NULL, 
	UNIQUE (legacy_key)
);

CREATE INDEX ix_mm_media_model_id ON mm_media (model_id);

CREATE INDEX ix_mm_media_sha256 ON mm_media (sha256);

CREATE INDEX mm_media_owner_model ON mm_media (owner_id, model_id, status);

CREATE INDEX ix_mm_media_dhash ON mm_media (dhash);

CREATE INDEX ix_mm_media_visibility ON mm_media (visibility);

CREATE INDEX ix_mm_media_owner_id ON mm_media (owner_id);

CREATE TABLE mm_albums (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	owner_id INTEGER NOT NULL, 
	model_id INTEGER, 
	title VARCHAR(180) NOT NULL, 
	description TEXT NOT NULL, 
	visibility VARCHAR(16) NOT NULL, 
	created_at INTEGER NOT NULL, 
	updated_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT mm_album_visibility CHECK (visibility IN ('private','public')), 
	FOREIGN KEY(owner_id) REFERENCES mm_users (id), 
	FOREIGN KEY(model_id) REFERENCES mm_models (id) ON DELETE SET NULL
);

CREATE INDEX ix_mm_albums_owner_id ON mm_albums (owner_id);

CREATE INDEX ix_mm_albums_model_id ON mm_albums (model_id);

CREATE TABLE mm_evidence (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	model_id INTEGER NOT NULL, 
	actor_id INTEGER NOT NULL, 
	field VARCHAR(80) NOT NULL, 
	value TEXT NOT NULL, 
	source_url TEXT NOT NULL, 
	note TEXT NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	reviewer_id INTEGER, 
	created_at INTEGER NOT NULL, 
	reviewed_at INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(model_id) REFERENCES mm_models (id) ON DELETE CASCADE, 
	FOREIGN KEY(actor_id) REFERENCES mm_users (id), 
	FOREIGN KEY(reviewer_id) REFERENCES mm_users (id)
);

CREATE INDEX ix_mm_evidence_model_id ON mm_evidence (model_id);

CREATE TABLE mm_claims (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	model_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	evidence TEXT NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	reviewer_id INTEGER, 
	created_at INTEGER NOT NULL, 
	reviewed_at INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(model_id) REFERENCES mm_models (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES mm_users (id), 
	FOREIGN KEY(reviewer_id) REFERENCES mm_users (id)
);

CREATE TABLE mm_shared_pages (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	owner_id INTEGER NOT NULL, 
	job_id INTEGER NOT NULL, 
	model_id INTEGER, 
	origin VARCHAR(20) NOT NULL, 
	action VARCHAR(20) NOT NULL, 
	rule TEXT NOT NULL, 
	hint TEXT NOT NULL, 
	url TEXT NOT NULL, 
	final_url TEXT NOT NULL, 
	title TEXT NOT NULL, 
	candidate TEXT NOT NULL, 
	encoding VARCHAR(40), 
	sha256 VARCHAR(64), 
	size_bytes INTEGER NOT NULL, 
	source MEDIUMBLOB, 
	extracted MEDIUMTEXT, 
	created_at INTEGER NOT NULL, 
	captured_at INTEGER, 
	reviewed_at INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES mm_users (id), 
	UNIQUE (job_id), 
	FOREIGN KEY(job_id) REFERENCES mm_jobs (id), 
	FOREIGN KEY(model_id) REFERENCES mm_models (id) ON DELETE SET NULL
);

CREATE INDEX ix_mm_shared_pages_action ON mm_shared_pages (action);

CREATE INDEX ix_mm_shared_pages_model_id ON mm_shared_pages (model_id);

CREATE TABLE mm_album_items (
	album_id INTEGER NOT NULL, 
	media_id INTEGER NOT NULL, 
	position INTEGER NOT NULL, 
	PRIMARY KEY (album_id, media_id), 
	FOREIGN KEY(album_id) REFERENCES mm_albums (id) ON DELETE CASCADE, 
	FOREIGN KEY(media_id) REFERENCES mm_media (id) ON DELETE CASCADE
);

CREATE TABLE mm_face_enrollments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	model_id INTEGER NOT NULL, 
	media_id INTEGER NOT NULL, 
	actor_id INTEGER NOT NULL, 
	consent_note TEXT NOT NULL, 
	created_at INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT mm_face_enrollment_unique UNIQUE (model_id, media_id), 
	FOREIGN KEY(model_id) REFERENCES mm_models (id) ON DELETE CASCADE, 
	FOREIGN KEY(media_id) REFERENCES mm_media (id) ON DELETE CASCADE, 
	FOREIGN KEY(actor_id) REFERENCES mm_users (id)
);

CREATE INDEX ix_mm_face_enrollments_model_id ON mm_face_enrollments (model_id);
