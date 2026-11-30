"""Synthetic profile and resume for tests (no personal data, no private files)."""


def sample_profile() -> dict:
    return {
        "personal": {
            "first_name": "Test",
            "last_name": "User",
            "email": "test@example.com",
            "phone": "+91 90000 00000",
            "linkedin_url": "https://www.linkedin.com/in/test",
            "city": "Mumbai",
            "state": "Maharashtra",
        },
        "preferences": {
            "target_titles": ["Product Manager", "Senior Product Manager"],
            "min_years_required": 3,
            "max_years_required": 10,
            "locations_india": ["Bengaluru", "Mumbai", "Gurugram"],
            "locations_abroad": ["Singapore"],
            "remote_ok": True,
            "exclude_companies": ["Bad Corp"],
            "exclude_keywords": ["intern", "APM"],
            "max_job_age_days": 14,
            "daily_min_new_jobs": 10,
        },
    }


def sample_resume() -> dict:
    return {
        "name": "Test User",
        "contact": [{"text": "test@example.com"}],
        "summary": "Product manager with 8+ years in fintech and payments.",
        "experience": [
            {
                "company": "PayCo",
                "location": "Mumbai",
                "roles": [
                    {
                        "title": "Senior Product Manager",
                        "dates": "2020 - now",
                        "groups": [{"bullets": ["Led UPI checkout used by 10M users."]}],
                    }
                ],
            }
        ],
        "skills": [{"label": "Product", "items": ["Roadmaps", "SQL"]}],
        "education": [{"rest": "MBA"}],
    }
