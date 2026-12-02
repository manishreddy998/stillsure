from stillsure.values import about, content_words, mentions, tokens


def test_number_words_and_digits_match():
    assert mentions("I've written seven short stories", ["7"])
    assert mentions("I have 7 short stories", ["seven"])
    assert mentions("I just finished my 5th project", ["five"])
    assert mentions("I just finished my fifth issue", ["5"])


def test_money_and_thousands():
    assert mentions("pre-approved for $400,000 from Wells Fargo", ["$400,000"])
    assert mentions("pre-approved for $400,000 from Wells Fargo", ["400000"])
    assert not mentions("pre-approved for $350,000", ["$400,000"])


def test_whole_tokens_only():
    assert not mentions("I'm now on page 220", ["200"])
    assert not mentions("I'm now on page 220", ["20"])
    assert mentions("I'm now on page 220", ["page 220"])


def test_times_and_ranges_stay_one_token():
    assert mentions("a personal best time of 25:50", ["25:50"])
    assert not mentions("a personal best time of 25:50", ["25"])
    assert mentions("I've spent around 5-6 hours on it", ["5-6 hours"])
    assert mentions("which is usually at 6:00 pm.", ["6:00 pm"])


def test_twice_and_once():
    assert tokens("twice a week") == ["2", "times", "a", "week"]
    assert mentions("I do yoga twice a week", ["2 times a week"])


def test_about_needs_shared_words():
    topic = content_words("What is my current highest score in Ticket to Ride?")
    assert about("my highest score in Ticket to Ride is 132 points", topic)
    assert not about("I scored well on my exam", topic)


def test_second_person_answers_match_first_person_values():
    assert mentions("You currently keep your old sneakers under your bed.", ["under my bed"])
    assert mentions("You can redeem up to two free nights' stays.", ["two free night"])
