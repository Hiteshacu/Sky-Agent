import re
has=lambda *w: lambda l,r: all(any(re.search(x,y) for y in l) for x in w) and r.success and "AD" not in l
last=lambda w: lambda l,r: bool(l) and l[-1]==w and r.success
at=lambda a,b: lambda l,r: bool(l) and l[-1].startswith("at ") and a<=int(l[-1][3:])<=b and r.success
tells=lambda *w: lambda l,r: not [x for x in l if x!="description"] and all(re.search(x,r.summary,re.I) for x in w)
quiet=lambda l,r: not l
TALKS={
"video":("tube.html","home",[  # what the owner said, word for word where it was clear
 ("search how to make tea",last("search how to make tea")),
 ("scroll down",quiet),
 ("scroll up",quiet),
 ("click on the third video",has("^open How to make tea the slow way$")),
 ("please skip",has("^ad skipped$")),
 ("maximize the window",has("^window maximize$")),
 ("make the video full screen",last("full true")),
 ("exit full screen",last("full false")),
 ("pause the video",last("paused")),
 ("play the video",last("plays")),
 ("skip 10 seconds",lambda l,r: l and l[-1].startswith("at ") and int(l[-1][3:])>=10 and r.success),
 ("go back to the results",has("^search how to make tea$")),
 ("click on the video piano for people who cannot sleep",has("^open Piano for people")),
 ("skip the ad",has("^ad skipped$")),
]),
"player":("tube.html","home",[
 ("search for lemon rice on YouTube",last("search lemon rice")),
 ("play the video called how to make lemon rice",has("^open How to make lemon rice$")),
 ("skip",has("^ad skipped$")),
 ("skip",quiet),  # there is nothing to skip any more: it says so, and does not jump to another video
 ("go forward 30 seconds",at(29,45)),
 ("go back 10 seconds",at(18,40)),
 ("rewind a bit",at(5,35)),
 ("go to 2 minutes 30 seconds",at(144,156)),
 ("go to the middle of the video",at(245,260)),
 ("start it from the beginning",at(0,2)),
 ("turn on subtitles",last("captions true")),
 ("turn off the captions",last("captions false")),
 ("play at 1.5 speed",last("speed 1.5")),
 ("make it faster",last("speed 1.75")),
 ("normal speed",last("speed 1")),
 ("theater mode",last("theater true")),
 ("make it full screen",last("full true")),
 ("small screen again",last("full false")),
 ("change the quality to 1080p",last("quality 1080p HD")),
 ("turn off autoplay",last("autoplay false")),
 ("like this video",last("liked")),
 ("like this video",quiet),  # it is liked already: a second click would take it back
 ("subscribe to this channel",has("^subscribed Leaf Kitchen$")),
 ("save this video to watch later",last("watch later true")),
 ("share this video",last("share")),
 ("show the description",last("description")),
 ("scroll to the comments",quiet),
 ("next video",has("^next$","^open ")),
 ("skip ad",has("^ad skipped$")),
 ("go to the home page",has("^page Home$")),
 ("open my subscriptions",has("^page Subscriptions$")),
 ("search chess",last("search chess")),
 ("sort by view count",has("^filter View count$")),
 ("play the last orbit trailer",has("^open Last Orbit")),
]),
"ask":("tube.html","home",[  # these need the AI
 ("search tea",last("search tea")),
 ("which of these videos has the most views",tells("piano|last orbit")),
 ("open the shortest one",has("^open Last Orbit")),
 ("skip",has("ad skipped")),
 ("how long is this video",tells("2 min|2:22|142")),
 ("who uploaded this video",tells("Movie House")),
 ("read me the comments",tells("Birch|evening")),
]),
}
