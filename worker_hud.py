"""Compact shift HUD and inventory icons drawn with the arcade's OpenGL pen."""
from arcade import rgb

INK = rgb('12121f',.96)
TRIM = rgb('404052')
GOLD = rgb('ffce88')
MUTED = rgb('a7a5ba')


def hearts(d,x,y,count,unit=1):
    for i in range(3):
        xx = x+i*24*unit
        points = ((0,4),(3,0),(7,0),(10,3),(13,0),(17,0),(20,4),(20,8),
                  (10,17),(0,8))
        def heart(scale,shade):
            d.poly(tuple((xx+(10+(a-10)*scale)*unit,-(y+(8+(b-8)*scale)*unit),0)
                         for a,b in points),shade)
        heart(1,rgb('d9858f') if i<count else rgb('685268'))
        heart(.80,rgb('fa6d7b') if i<count else rgb('282433'))
        if i<count:
            d.rect(xx+4*unit,y+3*unit,3*unit,2*unit,rgb('ffc9c9'))


def slot(d,x,y,index,active,enabled=True):
    size = 52
    outline = GOLD if active else TRIM
    d.rect(x,y,size,size,outline)
    d.rect(x+2,y+2,size-4,size-4,INK)
    d.rect(x+6,y+43,size-12,3,GOLD if active else rgb('28283a'))
    d.words(str(index+1),x+6,y+6,1.04,GOLD if active else MUTED)
    icon(d,x+26,y+25,index)
    if not enabled:
        d.rect(x+2,y+2,size-4,size-4,rgb('12121f',.64))


def hotbar(d,w,h,selected,torch,assigned=None):
    count = 3 if torch else 2
    step,size = 59,52
    left = w/2-(step*(count-1)+size)/2
    for i in range(count):
        slot(d,left+i*step,h-66,i,i==selected,assigned is None or i in (assigned,2))


def flashlight_slot(d,w,h,equipped):
    slot(d,w/2-26,h-66,2,equipped)


def icon(d,x,y,slot):
    def shape(points,shade):
        d.poly(tuple((x+a,-(y+b),0) for a,b in points),rgb(shade))
    if slot==0:
        shape(((-9,8),(-7,11),(13,-10),(11,-13)),'c79465')
        shape(((-15,3),(-3,14),(-8,18),(-20,8)),'f1c38b')
        shape(((-17,4),(-4,15),(-7,18),(-20,7)),'9a6649')
    elif slot==1:
        shape(((-14,-7),(14,-7),(14,0),(-2,0),(-4,13),(-11,13),(-9,0),(-14,0)),'aab5ca')
        shape(((-12,-6),(11,-6),(11,-3),(-12,-3)),'e7e7db')
        shape(((-10,5),(-4,5),(-5,12),(-11,12)),'535970')
    else:
        shape(((-11,8),(-11,1),(3,-7),(9,-5),(11,2),(-5,13)),'8199a5')
        shape(((2,-7),(10,-12),(17,-2),(9,3)),'ffd894')


def magazine_meter(d,w,h,ammo,progress,torch):
    x,y = w/2+(102 if torch else 72),h-62
    d.rect(x,y,116,44,INK)
    for i in range(3):
        left = x+12+i*12
        shade = GOLD if i<ammo else TRIM
        d.rect(left,y+13,7,12,shade)
        d.rect(left+1,y+10,5,3,shade)
    d.words(f'{ammo}/3',x+103,y+11,1.22,GOLD if ammo else rgb('fa8084'),align='right')
    if progress is not None:
        d.rect(x+12,y+30,92,3,TRIM)
        d.rect(x+12,y+30,92*progress,3,GOLD)
    elif not ammo:
        d.words('R  RELOAD',x+104,y+31,1.05,MUTED,align='right')
