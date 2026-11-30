# 复制为 secrets.py 并填入真实值。secrets.py 已被 .gitignore 忽略，不会进版本库。
#
# 注意：ESP32 只支持 2.4GHz 网络。双频合一的路由器一般可以直接用；
# 如果 2.4G 和 5G 是分开的，填不带 "5G" 后缀的那个名称。
#
# 板子上没有 secrets.py 时，固件会跳过路由器、直接开热点：
#   热点 pyCar / pycar1234，地址 http://192.168.4.1

WIFI_SSID = 'your-2.4g-ssid'
WIFI_PASSWORD = 'your-password'
