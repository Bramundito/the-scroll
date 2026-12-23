"""Publisher discovery endpoints and category relevance. See EDITORIAL_UPGRADE.md for adding sources."""

# (lane, category, publisher, feed URL, specialist affinity 0-1).
# Active discovery feeds. HTTP and extraction outcomes are logged per run.
FEEDS = [
 ('essential','INDONESIA','Detik','https://news.detik.com/rss',.25),
 ('essential','INDONESIA','CNN Indonesia','https://www.cnnindonesia.com/nasional/rss',0),
 ('essential','WORLD','Al Jazeera','https://www.aljazeera.com/xml/rss/all.xml',0),
 ('discovery','SCIENCE & DISCOVERY','NASA','https://www.nasa.gov/rss/dyn/breaking_news.rss',.95),
 ('discovery','SCIENCE & DISCOVERY','ScienceDaily','https://www.sciencedaily.com/rss/top/science.xml',.55),
 ('personal','GAMING & TECH','The Verge','https://www.theverge.com/rss/index.xml',.70),
 ('personal','GAMING & TECH','WIRED','https://www.wired.com/feed/rss',.70),
 ('personal','ART & CULTURE','Smithsonian Magazine','https://www.smithsonianmag.com/rss/latest_articles/',.85),

 ('essential','INDONESIA','ANTARA English','https://en.antaranews.com/rss/latest-news.xml',0),
 ('essential','INDONESIA','ANTARA News','https://www.antaranews.com/rss/top-news.xml',0),
 ('essential','INDONESIA','ANTARA News','https://www.antaranews.com/rss/ekonomi.xml',0),
 ('essential','JAKARTA','ANTARA News','https://www.antaranews.com/rss/metro.xml',0),
 ('essential','WORLD','BBC News','https://feeds.bbci.co.uk/news/world/rss.xml',0),
 ('essential','WORLD','The Guardian','https://www.theguardian.com/world/rss',0),
 ('essential','WORLD','BBC News','https://feeds.bbci.co.uk/news/business/rss.xml',0),
 ('personal','CREATIVE','Creative Boom','https://www.creativeboom.com/feed/',.95),
 ('personal','CREATIVE',"It's Nice That",'https://feeds2.feedburner.com/itsnicethat/SlXC',.95),
 ('personal','CREATIVE','Designboom','https://www.designboom.com/feed/',.85),
 ('personal','ART & CULTURE','Colossal','https://www.thisiscolossal.com/feed/',.95),
 ('personal','CREATIVE','Dezeen','https://www.dezeen.com/design/feed/',.80),
 ('personal','CREATIVE','Campaign Brief Asia','https://campaignbriefasia.com/feed/',.95),
 ('personal','CREATIVE','Event Marketer','https://www.eventmarketer.com/feed/',.95),
 ('personal','CREATIVE','The Dieline','https://thedieline.com/feed/',.85),
 ('personal','ART & CULTURE','Whiteboard Journal','https://www.whiteboardjournal.com/feed/',.95),
 ('personal','ART & CULTURE','USS Feed','https://ussfeed.com/feed/',.75),
 ('personal','ART & CULTURE','Manual Jakarta','https://manual.co.id/feed/',.85),
 ('personal','ART & CULTURE','The Guardian','https://www.theguardian.com/artanddesign/rss',.65),
 ('personal','ART & CULTURE','ANTARA News','https://www.antaranews.com/rss/lifestyle.xml',.25),
 ('personal','MUSIC & POP CULTURE','Pitchfork','https://pitchfork.com/rss/news/',.80),
 ('personal','MUSIC & POP CULTURE','Mixmag','https://mixmag.net/rss-category/news',.90),
 ('personal','MUSIC & POP CULTURE','MusicRadar','https://www.musicradar.com/feeds.xml',.85),
 ('personal','MUSIC & POP CULTURE','Stereogum','https://www.stereogum.com/feed/',.80),
 ('personal','MUSIC & POP CULTURE','The Guardian','https://www.theguardian.com/music/rss',.60),
 ('personal','MUSIC & POP CULTURE','ANTARA News','https://www.antaranews.com/rss/hiburan.xml',.25),
 ('personal','GAMING & TECH','GamesIndustry.biz','https://www.gamesindustry.biz/rss/gamesindustry_news_feed.rss',.55),
 ('discovery','CULTURE & DISCOVERY','VICE','https://www.vice.com/en/feed/',.70),
 ('discovery','CULTURE & DISCOVERY','The Guardian','https://www.theguardian.com/lifeandstyle/rss',.25),
 ('discovery','SCIENCE & DISCOVERY','BBC News','https://feeds.bbci.co.uk/news/science_and_environment/rss.xml',.35),
 ('discovery','SCIENCE & DISCOVERY','Ars Technica','https://feeds.arstechnica.com/arstechnica/index',.30),
]

# Candidate public WordPress archives. The APIs may be disabled, blocked, or
# return no articles. We test at runtime and skip failures. No credentials.
# Non-WordPress publishers remain in the RSS pool; no arbitrary scraping.
ARCHIVES = [
 ('personal','CREATIVE','Designboom','https://www.designboom.com',.85),
 ('personal','ART & CULTURE','Colossal','https://www.thisiscolossal.com',.95),
 ('personal','CREATIVE','Campaign Brief Asia','https://campaignbriefasia.com',.95),
 ('personal','CREATIVE','The Dieline','https://thedieline.com',.85),
 ('personal','CREATIVE','Event Marketer','https://www.eventmarketer.com',.95),
 ('personal','ART & CULTURE','Whiteboard Journal','https://www.whiteboardjournal.com',.95),
 ('personal','ART & CULTURE','Manual Jakarta','https://manual.co.id',.85),
 ('personal','ART & CULTURE','USS Feed','https://ussfeed.com',.75),
 ('personal','MUSIC & POP CULTURE','Stereogum','https://www.stereogum.com',.80),
 ('discovery','CULTURE & DISCOVERY','VICE','https://www.vice.com',.70),
 ('discovery','SCIENCE & DISCOVERY','Ars Technica','https://arstechnica.com',.45),
]

# Same-host article discovery routes verified on the GitHub-hosted trial.
# Reserve this for public landing pages that advertise dated article links.
ARTICLE_PAGES = [
    ('essential', 'INDONESIA', 'Kompas', 'https://www.kompas.com/', .35),
    ('personal', 'FASHION', "Harper's Bazaar", 'https://www.harpersbazaar.com/', .8),
    ('personal', 'FASHION', "Harper's Bazaar Indonesia", 'https://harpersbazaar.co.id/', .9),
    ('personal', 'ARCHITECTURE & DESIGN', 'Casa Indonesia', 'https://casaindonesia.com/', .95),
]
