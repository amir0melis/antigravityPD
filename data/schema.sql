pragma foreign_keys = on;
pragma foreign_keys;

create table if not exists users(
	user_id integer primary key,
	telegram_id integer not null unique,
	group_number text,
	role text not null default 'студент'
	
	--constraint chk_role check (role in ('студент', 'преподаватель')) ??
);

create table if not exists schedule(
	id integer primary key,
	group_number text not null,
	day text not null,
	time text not null,
	subject text not null,
	room text,
	source text,
	is_demo integer not null default 0, 
	
	--formate - days, if we use 21/11/2026 it will be another code
	/*constraint chk_day check (day in (
								'Понедельник',
								'Вторник',
								'Среда',
								'Четверг',
								'Пятница',
								'Суббота',
								'Воскресенье')),*/
	constraint chk_is_demo check (is_demo in (0, 1))						
);

create table if not exists knowledge(
	id integer primary key,
	category text not null,
	question text not null, 
	answer text not null, 
	keywords text, 
	source text, 
	checked_at text, 
	is_demo integer not null default 0, 
	
	constraint chk_is_demo check (is_demo in (0, 1))	
);

create table if not exists rooms(
	id integer primary key,
	room text not null, 
	building text not null, 
	address text not null, 
	floor integer, 
	source text,
	
	constraint uq_room_building unique (room, building)
);

create table if not exists academic(
	id integer primary key,
	user_id integer not null,
	subject text not null, 
	current_points integer not null default 0, 
	required_points integer not null, 
	max_points integer not null,
	
	constraint fk_academic_user foreign key(user_id) references users(user_id),
	constraint fk_academic_subject unique (user_id, subject),
	constraint chk_current_point check (current_points >=0 and current_points <= max_points),
	constraint chk_required_points check (required_points>=0 and required_points <= max_points),
	constraint chk_max_points check (max_points >= 0)
);
-- Indexes

CREATE INDEX IF NOT EXISTS idx_schedule_group_day
ON schedule(group_number, day);

CREATE INDEX IF NOT EXISTS idx_knowledge_category
ON knowledge(category);
















