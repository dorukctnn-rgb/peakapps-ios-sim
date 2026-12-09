# person.mp4: frame for frame the timeline of the camera file of the chosen capture (4 s still + seg-w2 x14), framed for
# the 1080x1200 panel: the woman whole (source rows 220-1700 scaled to 1200 high), the sides a blurred copy.
#   bash build_person.sh <seg-w2.mp4> <out person.mp4>
set -e
ffmpeg -loglevel error -y -i "$1" -filter_complex "[0]split[a][b];[a]crop=1080:1200:0:360,boxblur=28:2,eq=brightness=-0.06[bg];[b]crop=1080:1480:0:220,scale=-2:1200:flags=lanczos[fg];[bg][fg]overlay=(W-w)/2:0,format=yuv420p" -an -c:v libx264 -crf 15 -preset medium seg-panel.mp4
ffmpeg -loglevel error -y -stream_loop 13 -i seg-panel.mp4 -vf "tpad=start_duration=4:start_mode=clone" -an -c:v libx264 -crf 16 -preset medium -g 30 "$2"
ffprobe -v error -count_frames -show_entries stream=nb_read_frames,width,height:format=duration -of csv=p=0 "$2"
