def production(core, sides=(0, 2)):
    builds, configs = [], {}
    def place(x,y,block,rotation=0,value=None):
        for _ in range(side):
            x,y=-y,x
        x,y=x+core['x'],y+core['y']
        builds.append(dict(kind='BUILD',x=x,y=y,block=block,rotation=(rotation+side)%4))
        if value:
            configs[x,y]=value
    for side in sides:
        place(1,5,'additive-reconstructor')
        place(-2,5,'air-factory',value='flare')
        place(-2,3,'unloader',value='silicon')
        place(0,3,'unloader',value='graphite')
        place(2,3,'unloader',value='silicon')
        place(-5,5,'power-node-large')
    return builds, configs


def configure(o, configs):
    actions=[]
    for b in o['structures']:
        point=b['x'],b['y']
        if point in configs and 'config' in b:
            value=configs[point]
            if b['config'] != ('0' if value=='flare' else value):
                actions.append(dict(kind='CONFIG',x=point[0],y=point[1],value=value))
    return actions
