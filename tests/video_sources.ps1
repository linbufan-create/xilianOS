# Host VFS tests link the real screen and device drivers against simulated ports.
$videoSources = @('-I', "$root/tests/ports", "$root/tests/ports/video_model.c",
                  "$root/kernel/console.c", "$root/kernel/video.c", "$root/kernel/devfs.c")
